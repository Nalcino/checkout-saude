from app.model.base import EncryptedText


def test_encrypted_text_hides_the_value_and_reads_it_back():
    column = EncryptedText()
    stored = column.process_bind_param("Marina Lopes", None)
    assert "Marina" not in stored
    assert stored != column.process_bind_param("Marina Lopes", None)
    assert column.process_result_value(stored, None) == "Marina Lopes"
