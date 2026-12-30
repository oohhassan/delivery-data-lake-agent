"""Clicks through the chat screen without a browser."""

from streamlit.testing.v1 import AppTest


def click(app, label):
    next(b for b in app.button if b.label == label).click().run(timeout=60)
    assert not app.exception


def test_ask_save_and_delete():
    app = AppTest.from_file("../app.py").run(timeout=60)
    assert not app.exception
    click(app, "Which shipping method is late most?")
    assert app.dataframe[0].value.iloc[0].tolist() == ["First Class", 9602, 100.0]
    click(app, "Create a bucket called reports")
    click(app, "Save that to reports as late.csv")
    click(app, "Delete late.csv from reports")
    assert "delete the file reports/late.csv" in app.warning[0].value
    assert app.chat_input[0].disabled  # nothing else can happen until you decide
    click(app, "Don't delete")
    assert any("late.csv" in c.value for c in app.sidebar.caption)
    click(app, "Delete late.csv from reports")
    click(app, "Approve")
    assert not any("late.csv" in c.value for c in app.sidebar.caption)
