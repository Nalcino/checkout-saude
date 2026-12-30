import logging
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app import security
from app.database import set_integration
from app.gateway.google import Calendar, Event, Google, Period, RefusedError
from app.model import GoogleEvent, GoogleLink, GoogleStatus, Organization, Professional, User
from app.model.errors import ConflictError, InvalidError, NotFoundError, UnavailableError
from app.repository.appointment_repository import AppointmentRepository
from app.repository.audit_repository import AuditRepository
from app.repository.google_repository import GoogleRepository, Missing, by_hash
from app.repository.organization_repository import OrganizationRepository

logger = logging.getLogger("app")

LINK_HOURS = 72
STATE_MINUTES = 15
# Por profissional e por vez. O restante vai na passada seguinte.
EVENTS_PER_CALL = 20
PUSH_SECONDS = 8
MAX_PERIOD = timedelta(days=45)
NOT_CONFIGURED = "O Google Agenda não está configurado neste servidor"
DEAD_LINK = "Este link não vale mais. Peça outro a quem o enviou"
START_AGAIN = "A autorização expirou. Abra o link de novo"


@dataclass(frozen=True)
class Busy:
    periods: list[tuple[uuid.UUID, Period]]
    # Não foi possível consultar: a tela avisa em vez de mostrar como livre.
    unknown: list[uuid.UUID]


def current_status(link: GoogleLink | None) -> GoogleStatus:
    if not link:
        return GoogleStatus.OFF
    expired = not link.link_expires_at or link.link_expires_at <= datetime.now(UTC)
    if link.status == GoogleStatus.WAITING and expired:
        return GoogleStatus.OFF
    return GoogleStatus(link.status)


class GoogleService:
    """O Google Agenda dos profissionais de uma clínica."""

    def __init__(
        self, db: Session, organization_id: uuid.UUID, gateway: Google | None, public_url: str = ""
    ):
        self.db = db
        self.organization_id = organization_id
        self.gateway = gateway
        self.public_url = public_url
        self.links = GoogleRepository(db, organization_id)
        self.professionals = AppointmentRepository(db, organization_id)
        self.audit = AuditRepository(db)

    # Conexão

    def create_link(self, actor: User, professional_id: uuid.UUID) -> str:
        """Código de uso único para o profissional autorizar, sem ter conta no CRM."""
        if not self.gateway:
            raise UnavailableError(NOT_CONFIGURED)
        professional = self.professionals.professional_locked(professional_id)
        if not professional:
            raise NotFoundError("Profissional não encontrado")
        if not professional.active:
            raise ConflictError("Reative o profissional antes de conectar a agenda dele")
        link = self.links.get(professional_id, lock=True)
        if link and link.status == GoogleStatus.CONNECTED:
            raise ConflictError("A agenda já está conectada. Desconecte antes de trocar")
        if not link:
            link = GoogleLink(professional_id=professional_id, organization_id=self.organization_id)
            self.db.add(link)
        token = security.new_token()
        # Uma autorização que venceu continua à vista até alguém refazer a conexão.
        if link.status != GoogleStatus.BROKEN:
            link.status = GoogleStatus.WAITING
        link.link_hash = security.digest(token)
        link.link_expires_at = datetime.now(UTC) + timedelta(hours=LINK_HOURS)
        _forget_state(link)
        self.audit.add("google.link_created", actor_id=actor.id, target_id=professional_id)
        self.db.commit()
        return token

    def disconnect(self, actor: User, professional_id: uuid.UUID) -> None:
        """Vale mesmo com o Google fora do ar: a autorização é apagada aqui primeiro."""
        link = self.links.get(professional_id, lock=True)
        if not link or link.status == GoogleStatus.OFF:
            raise NotFoundError("Nenhuma agenda conectada")
        refresh = link.refresh_token
        link.status = GoogleStatus.OFF
        link.link_hash = link.link_expires_at = None
        link.refresh_token = link.calendar_id = link.calendar_name = None
        _forget_state(link)
        self.audit.add("google.disconnected", actor_id=actor.id, target_id=professional_id)
        self.db.commit()
        if refresh and self.gateway:
            _revoke(self.gateway, refresh)

    # Do Google para o CRM

    def busy(self, period: Period) -> Busy:
        if not timedelta(0) < period.end - period.start <= MAX_PERIOD:
            raise InvalidError("Escolha um período de até 45 dias", "end")
        gateway, links = self.gateway, self.links.connected() if self.gateway else []
        if not gateway or not links:
            return Busy([], [])

        def ask(access: tuple[str, str]) -> list[Period] | UnavailableError:
            try:
                return gateway.busy(*access, period, cached=True)
            except UnavailableError as error:
                return error

        # Lidos antes: a sessão do banco não pode ser usada em paralelo.
        access = [(str(link.refresh_token), str(link.calendar_id)) for link in links]
        with ThreadPoolExecutor(max_workers=8) as pool:
            answers = [*pool.map(ask, access)]
        periods, unknown = [], []
        for link, answer in zip(links, answers, strict=True):
            if isinstance(answer, UnavailableError):
                unknown.append(link.professional_id)
                if isinstance(answer, RefusedError):
                    self._break(link)
            else:
                periods += [(link.professional_id, p) for p in answer]
        self.db.commit()
        return Busy(periods, unknown)

    def ensure_free(self, professional_id: uuid.UUID, period: Period) -> None:
        """Consulta na hora. Sem resposta do Google, não marca: poderia haver outra pessoa."""
        link = self.links.get(professional_id)
        if not self.gateway or not link or link.status != GoogleStatus.CONNECTED:
            return
        try:
            found = self.gateway.busy(str(link.refresh_token), str(link.calendar_id), period)
        except RefusedError:
            # Esperar o profissional conectar de novo pararia as vendas. A tela mostra o aviso.
            self._break(link)
            return
        if any(p.start < period.end and p.end > period.start for p in found):
            raise ConflictError(
                "O profissional está ocupado nesse horário no Google Agenda", "starts_at"
            )

    # Do CRM para o Google

    def push(self) -> None:
        """Deixa a agenda "ANX" igual à do CRM.

        Compara em vez de guardar uma fila: o que falhar é achado de novo na próxima passada.
        Nunca derruba a ação que a chamou, que já está gravada.
        """
        if not self.gateway:
            return
        self._forget_abandoned(self.gateway)
        started = time.monotonic()
        for found in self.links.connected():
            if time.monotonic() - started > PUSH_SECONDS:
                break  # o Google está lento, e há alguém esperando a tela
            link = self.links.claim(found.professional_id)
            if not link:
                continue
            try:
                self._push(self.gateway, link)
            except RefusedError:
                self._break(link)
            except UnavailableError:
                logger.warning("O Google não recebeu parte das consultas")
            self.db.commit()

    def _forget_abandoned(self, gateway: Google) -> None:
        """Não guarda uma autorização que ninguém usa."""
        tokens = []
        for link in self.links.abandoned(datetime.now(UTC)):
            tokens.append(str(link.refresh_token))
            link.refresh_token = None
            _forget_state(link)
        self.db.commit()
        for token in tokens:
            _revoke(gateway, token)

    def _push(self, gateway: Google, link: GoogleLink) -> None:
        refresh, target = str(link.refresh_token), str(link.target_id)
        for event in self.links.leftover(link.professional_id, EVENTS_PER_CALL):
            gateway.delete_event(refresh, target, event.appointment_id.hex)
            self.db.delete(event)
        now = datetime.now(UTC)
        for item in self.links.missing(link.professional_id, now, EVENTS_PER_CALL):
            appointment = item.appointment
            gateway.save_event(refresh, target, self._event(item))
            if event := item.event:
                event.starts_at, event.ends_at = appointment.starts_at, appointment.ends_at
            else:
                self.db.add(
                    GoogleEvent(
                        appointment_id=appointment.id,
                        professional_id=link.professional_id,
                        organization_id=self.organization_id,
                        starts_at=appointment.starts_at,
                        ends_at=appointment.ends_at,
                    )
                )

    def _event(self, item: Missing) -> Event:
        """Sai da nossa proteção: só o primeiro nome, sem telefone nem procedimento."""
        appointment = item.appointment
        card = (
            f"{self.public_url}/?clinica={self.organization_id}"
            f"&funil={item.pipeline_id}&card={appointment.opportunity_id}"
        )
        return Event(
            id=appointment.id.hex,
            summary=f"Consulta: {item.contact_name.split()[0]}",
            description=f"Marcada no CRM da ANX. Para mudar o horário, use o CRM.\n{card}",
            period=Period(appointment.starts_at, appointment.ends_at),
        )

    def _break(self, link: GoogleLink) -> None:
        if link.status == GoogleStatus.CONNECTED:
            link.status = GoogleStatus.BROKEN
            self.audit.add("google.broken", actor_id=None, target_id=link.professional_id)


@dataclass(frozen=True)
class Invitation:
    organization_name: str
    professional_name: str


class GoogleConnection:
    """O caminho de quem abre o link. Não há usuário: o código recebido é a única credencial."""

    def __init__(self, db: Session, gateway: Google | None, public_url: str):
        if not gateway:
            raise UnavailableError(NOT_CONFIGURED)
        self.db = db
        self.gateway = gateway
        self.public_url = public_url

    def invitation(self, token: str) -> Invitation:
        _, organization, professional = self._by_link(token)
        return Invitation(organization.name, professional.name)

    def begin(self, token: str) -> tuple[str, str]:
        """Devolve o endereço do Google e o código que prende a volta a este navegador."""
        link, _, _ = self._by_link(token)
        state, verifier = security.new_token(), security.new_token()
        link.state_hash = security.digest(state)
        link.state_expires_at = datetime.now(UTC) + timedelta(minutes=STATE_MINUTES)
        link.verifier = verifier
        self.db.commit()
        return self.gateway.consent_url(state, verifier), state

    def finish(self, state: str, cookie: str | None, code: str) -> list[Calendar]:
        """Só aceita a volta no mesmo navegador que saiu.

        Sem isto, alguém mandaria o endereço do Google a outra pessoa e receberia a agenda dela.
        """
        if state != cookie:
            raise ConflictError("Termine no mesmo navegador em que você abriu o link")
        link, _ = self._by_state(state)
        if not link.verifier:
            raise ConflictError(START_AGAIN)
        verifier, link.verifier = link.verifier, None  # cada volta vale uma vez
        try:
            refresh = self.gateway.exchange(code, verifier)
        except RefusedError:
            raise ConflictError(START_AGAIN) from None
        link.refresh_token = refresh
        self.db.commit()
        return self._calendars(link)

    def choose(self, cookie: str | None, calendar_id: str) -> None:
        link, organization = self._by_state(cookie)
        if not link.refresh_token or link.verifier:
            raise ConflictError(START_AGAIN)
        refresh = link.refresh_token
        calendar = next((c for c in self._calendars(link) if c.id == calendar_id), None)
        if not calendar:
            raise InvalidError("Agenda não encontrada nesta conta", "calendar_id")
        if not link.target_id or not self.gateway.has_calendar(refresh, link.target_id):
            link.target_id = self.gateway.create_calendar(refresh, f"ANX · {organization.name}")
            self.db.execute(
                delete(GoogleEvent).where(GoogleEvent.professional_id == link.professional_id)
            )
        link.calendar_id, link.calendar_name = calendar.id, calendar.name
        link.status = GoogleStatus.CONNECTED
        link.link_hash = link.link_expires_at = None
        _forget_state(link)
        AuditRepository(self.db).add(
            "google.connected", actor_id=None, target_id=link.professional_id
        )
        # A linha deixa de ter o código que a mostrava, mas a clínica continua definida.
        self.db.commit()
        GoogleService(self.db, organization.id, self.gateway, self.public_url).push()

    def _calendars(self, link: GoogleLink) -> list[Calendar]:
        # A nossa não serve: as próprias consultas apareceriam como horário ocupado.
        found = self.gateway.calendars(str(link.refresh_token))
        return [c for c in found if c.id != link.target_id]

    def _by_link(self, token: str) -> tuple[GoogleLink, Organization, Professional]:
        link, organization = self._find(GoogleLink.link_hash, token, NotFoundError(DEAD_LINK))
        professional = AppointmentRepository(self.db, organization.id).professional_locked(
            link.professional_id
        )
        if not professional or not professional.active:
            raise NotFoundError(DEAD_LINK)
        return link, organization, professional

    def _by_state(self, state: str | None) -> tuple[GoogleLink, Organization]:
        return self._find(GoogleLink.state_hash, state or "", ConflictError(START_AGAIN))

    def _find(
        self, column, token: str, error: NotFoundError | ConflictError
    ) -> tuple[GoogleLink, Organization]:
        hashed = security.digest(token)
        set_integration(self.db, hashed)
        found = by_hash(self.db, column, hashed)
        if not found:
            raise error
        # Daqui em diante, o banco mostra só a clínica dona do link, e se estiver ativa.
        set_integration(self.db, hashed, found.organization_id)
        organization = OrganizationRepository(self.db).get_visible(found.organization_id)
        link = GoogleRepository(self.db, found.organization_id).get(
            found.professional_id, lock=True
        )
        if not organization or not link:
            raise error
        # Relidos com a trava: outra aba pode ter concluído ou gerado outro link.
        is_link = column is GoogleLink.link_hash
        current = link.link_hash if is_link else link.state_hash
        expires = link.link_expires_at if is_link else link.state_expires_at
        if current != hashed or not expires or expires <= datetime.now(UTC):
            raise error
        return link, organization


def _revoke(gateway: Google, refresh: str) -> None:
    try:
        gateway.revoke(refresh)
    except UnavailableError:
        logger.warning("O Google não confirmou o fim de uma autorização")


def _forget_state(link: GoogleLink) -> None:
    link.state_hash = link.state_expires_at = link.verifier = None
