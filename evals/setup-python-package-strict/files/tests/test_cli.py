from csvtidy.cli import main


def test_prints_tidy_csv(tmp_path, capsys):
    path = tmp_path / "in.csv"
    path.write_text("First Name,Age\n Ann , \n", encoding="utf-8")
    assert main([str(path), "--blank", "?"]) == 0
    assert capsys.readouterr().out.splitlines() == ["first_name,age", "Ann,?"]
