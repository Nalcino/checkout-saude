import uuid

import pytest


@pytest.fixture
def charge(people, charge_body):
    response = people["professional"].post("/charges", json=charge_body())
    assert response.status_code == 201, response.text
    return response.json()


def test_full_negotiation(people, charge):
    professional, seller, url = people["professional"], people["seller"], f"/charges/{charge['id']}"
    assert seller.get("/charges?status=new").json()[0]["patient_name"] == "Marina Lopes"
    assert seller.post(f"{url}/contact").json()["status"] == "contacted"
    assert seller.put(f"{url}/discount", json={"discount_bps": 1500}).status_code == 400
    assert seller.post(f"{url}/discount-request", json={"discount_bps": 1500}).status_code == 200
    decision = {"discount_bps": 1500, "approve": True}
    assert professional.post(f"{url}/discount-decision", json=decision).status_code == 200
    result = seller.put(f"{url}/discount", json={"discount_bps": 1500}).json()
    assert result["price_cents"] == 850_000
    assert result["commission_cents"] == 42_500
    assert result["professional_net_cents"] is None
    detail = professional.get(url).json()
    assert detail["charge"]["professional_net_cents"] == 790_500
    assert detail["charge"]["patient_phone"] == "1155550142"
    assert detail["history"][0]["action"] == "charge.discount_set"


ROUTES = [
    ("GET", "", None),
    ("PUT", "", "edit"),
    ("POST", "/cancel", None),
    ("POST", "/contact", None),
    ("POST", "/refuse", None),
    ("POST", "/reopen", None),
    ("PUT", "/discount", {"discount_bps": 100}),
    ("POST", "/discount-request", {"discount_bps": 2000}),
    ("POST", "/discount-decision", {"discount_bps": 2000, "approve": True}),
]


@pytest.mark.parametrize("who", ["other_professional", "other_seller", "admin"])
@pytest.mark.parametrize(("method", "path", "body"), ROUTES)
def test_nobody_else_reaches_the_charge(people, charge, charge_body, who, method, path, body):
    if body == "edit":
        body = charge_body()
        del body["request_id"], body["patient_consent"]
    response = people[who].request(method, f"/charges/{charge['id']}{path}", json=body)
    assert response.status_code in (403, 404)
    assert "Marina" not in response.text
    if who != "admin":
        assert people[who].get("/charges").json() == []


@pytest.mark.parametrize(("method", "path", "_body"), ROUTES)
def test_every_route_requires_login(client, method, path, _body):
    url = f"/charges/{uuid.uuid4()}{path}"
    assert client.request(method, url, json={}).status_code == 401
    assert client.get("/charges").status_code == 401


def test_every_api_route_is_protected_except_the_known_public_ones(app, client):
    public = {"/health", "/auth/login", "/auth/accept-invite"}
    checked = 0
    for path, methods in app.openapi()["paths"].items():
        for method in methods:
            if path in public:
                continue
            real = path.replace("{user_id}", str(uuid.uuid4())).replace(
                "{charge_id}", str(uuid.uuid4())
            )
            assert client.request(method.upper(), real).status_code == 401, path
            checked += 1
    assert checked >= 15


def test_roles_cannot_do_each_others_work(people, charge, charge_body):
    url = f"/charges/{charge['id']}"
    decision = {"discount_bps": 1500, "approve": True}
    assert people["seller"].post(f"{url}/discount-decision", json=decision).status_code == 403
    assert people["seller"].post("/charges", json=charge_body()).status_code == 403
    assert people["professional"].post(f"{url}/contact").status_code == 403


def test_decision_must_match_the_pending_request(people, charge):
    url = f"/charges/{charge['id']}"
    people["seller"].post(f"{url}/discount-request", json={"discount_bps": 2000})
    decision = {"discount_bps": 1500, "approve": True}
    response = people["professional"].post(f"{url}/discount-decision", json=decision)
    assert response.status_code == 409


def test_editing_drops_the_old_approval(people, charge, charge_body):
    url = f"/charges/{charge['id']}"
    professional, seller = people["professional"], people["seller"]
    seller.post(f"{url}/discount-request", json={"discount_bps": 2000})
    professional.post(f"{url}/discount-decision", json={"discount_bps": 2000, "approve": True})
    seller.put(f"{url}/discount", json={"discount_bps": 2000})
    body = charge_body(amount_cents=2_000_000)
    del body["request_id"], body["patient_consent"]
    edited = professional.put(url, json=body)
    assert edited.status_code == 200, edited.text
    assert edited.json()["discount_bps"] == edited.json()["discount_limit_bps"] == 1000


def test_repeated_submission_does_not_duplicate(people, charge_body):
    body = charge_body()
    professional = people["professional"]
    assert professional.post("/charges", json=body).status_code == 201
    assert professional.post("/charges", json=body).status_code == 409
    assert len(professional.get("/charges").json()) == 1


def test_cancelled_charge_hides_the_contact_from_the_seller(people, charge):
    url = f"/charges/{charge['id']}"
    assert people["professional"].post(f"{url}/cancel").status_code == 200
    seen = people["seller"].get(url).json()["charge"]
    assert seen["patient_phone"] is None and seen["patient_email"] is None
    assert people["seller"].post(f"{url}/contact").status_code == 409


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("patient_consent", False),
        ("amount_cents", 0),
        ("amount_cents", 10.5),
        ("max_discount_bps", 9001),
        ("patient_phone", "123"),
        ("patient_name", "Marina\u0000Lopes"),
        ("included", []),
        ("commission_bps", 0),
        ("seller_id", str(uuid.uuid4())),
    ],
)
def test_invalid_data_is_refused_without_echoing_it(people, charge_body, field, value):
    response = people["professional"].post("/charges", json=charge_body(**{field: value}))
    assert response.status_code == 400
    assert response.json()["errors"][0]["field"].startswith(field)
    assert "Marina" not in response.text


def test_pagination(people, charge_body):
    professional = people["professional"]
    ids = [professional.post("/charges", json=charge_body()).json()["id"] for _ in range(3)]
    first = professional.get("/charges?limit=2").json()
    rest = professional.get(f"/charges?limit=2&before={first[-1]['id']}").json()
    assert [c["id"] for c in first + rest] == ids[::-1]
