"""A frase de empate com a LCI só cita produtos que estão na comparação,
no formato do próprio produto (regressão: LCI x Tesouro Prefixado citava um Tesouro Selic)."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("streamlit", reason="streamlit não instalado")

from streamlit.testing.v1 import AppTest  # noqa: E402

APP = str(Path(__file__).resolve().parent.parent / "app.py")


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    monkeypatch.setenv("COMPARA_RF_OFFLINE", "1")
    yield


def _simula(at: AppTest) -> AppTest:
    botoes = [b for b in at.button if b.key == "btn_simular"]
    if botoes:  # no fluxo com botão Simular
        botoes[0].click().run()
    return at


def _porque(at: AppTest) -> str:
    textos = [m.value for m in at.markdown if "porque-titulo" in m.value and "Por que este resultado" in m.value]
    assert textos, "bloco 'Por que este resultado?' não encontrado"
    return textos[-1]


def _app_lci_e_tesouro_prefixado() -> AppTest:
    at = AppTest.from_file(APP, default_timeout=90)
    at.run()
    # Remove o CDB (p2) e deixa LCI (CDI) x Tesouro Prefixado.
    at.button(key="p2_remove").click().run()
    at.selectbox(key="p3_subtipo_tesouro").set_value("Tesouro Prefixado").run()
    return _simula(at)


def test_empate_cita_o_tesouro_prefixado_e_nao_um_tesouro_selic():
    at = _app_lci_e_tesouro_prefixado()
    assert not at.exception, [str(e) for e in at.exception]
    texto = _porque(at)
    assert "Para empatar com a LCI" in texto
    assert "Tesouro Prefixado precisaria pagar" in texto
    assert "ao ano</b> antes do IR" in texto
    assert "Selic" not in texto


def test_empate_do_tesouro_selic_fala_em_selic_mais_spread():
    at = AppTest.from_file(APP, default_timeout=90)
    at.run()
    at.button(key="p2_remove").click().run()
    at.selectbox(key="p3_subtipo_tesouro").set_value("Tesouro Selic").run()
    _simula(at)
    assert not at.exception, [str(e) for e in at.exception]
    texto = _porque(at)
    assert "Tesouro Selic precisaria pagar" in texto
    assert "Selic + " in texto
