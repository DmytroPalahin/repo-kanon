from csvtidy.tidy import tidy_header, tidy_row


def test_header_is_snake_case():
    assert tidy_header("  First Name ") == "first_name"
    assert tidy_header("e-mail") == "e_mail"


def test_blank_cells_are_replaced():
    assert tidy_row([" a ", "  ", ""], blank="NA") == ["a", "NA", "NA"]
