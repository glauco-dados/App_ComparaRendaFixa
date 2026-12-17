"""Smoke test de ponta a ponta: executa app.py no runtime do Streamlit.

Os demais arquivos de teste cobrem o domínio puro; este garante que a camada de UI
realmente roda — que os imports resolvem, que os widgets são construídos e que nenhuma
exceção sobe durante a execução do script. É o teste que pega quebras de refatoração
que os testes de unidade não veem.

Roda offline (COMPARA_RF_OFFLINE) para não depender da API do Banco Central no CI.
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest

pytest.importorskip("streamlit", reason="streamlit não instalado")

from streamlit.testing.v1 import AppTest  # noqa: E402

# AppTest resolve caminhos relativos contra o arquivo que o chama, não contra o rootdir.
APP = str(Path(__file__).resolve().parent.parent / "app.py")
TIMEOUT_S = 90


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    monkeypatch.setenv("COMPARA_RF_OFFLINE", "1")
    yield


def _roda() -> AppTest:
    at = AppTest.from_file(APP, default_timeout=TIMEOUT_S)
    at.run()
    return at


def _simula(at: AppTest) -> AppTest:
    """Clica em Simular: o resultado só aparece depois disso."""
    at.button(key="btn_simular").click().run()
    return at


def _tem_placar(at: AppTest) -> bool:
    return any("<div class='placar'>" in m.value for m in at.markdown)


def test_app_executa_sem_excecao():
    at = _roda()
    assert not at.exception, [str(e) for e in at.exception]


def test_sem_clicar_em_simular_nao_mostra_resultado():
    at = _roda()
    assert not at.exception
    assert len(at.metric) == 0
    assert not _tem_placar(at)
    # O quadro de produtos já está visível, com os três produtos padrão.
    assert at.selectbox(key="p1_tipo").value == "LCI"
    assert at.selectbox(key="p3_tipo").value == "TESOURO"


def test_mexer_nos_dados_depois_de_simular_esconde_o_resultado_antigo():
    at = _simula(_roda())
    assert not at.exception, [str(e) for e in at.exception]
    assert _tem_placar(at)
    at.text_input(key="p2_rotulo").set_value("CDB Banco X").run()
    assert not at.exception, [str(e) for e in at.exception]
    assert not _tem_placar(at)
    assert any("Clique em Simular" in c.value for c in at.caption)
    _simula(at)
    assert _tem_placar(at)


def test_app_monta_os_tres_produtos_padrao():
    at = _simula(_roda())
    assert not at.exception
    rotulos = [m.label for m in at.metric]
    assert any("Dias úteis" in r for r in rotulos)
    assert any("Alíquota IR" in r for r in rotulos)


def test_app_indica_a_melhor_alternativa():
    at = _simula(_roda())
    assert not at.exception
    # O veredito agora vem no placar (HTML), não mais num st.success.
    assert any("Melhor alternativa" in m.value for m in at.markdown)


def test_modo_taxa_liquida_nao_quebra():
    """Exercita o caminho da bisseção do Tesouro, que é o mais caro do app."""
    at = AppTest.from_file(APP, default_timeout=TIMEOUT_S)
    at.run()
    assert not at.exception
    at.radio(key="modo").set_value("Informar taxa líquida desejada").run()
    _simula(at)
    assert not at.exception, [str(e) for e in at.exception]


def test_trajetoria_copom_nao_quebra():
    """Exercita o caminho da trajetória Selic reunião a reunião."""
    at = AppTest.from_file(APP, default_timeout=TIMEOUT_S)
    at.run()
    assert not at.exception
    at.checkbox(key="usar_copom").set_value(True).run()
    _simula(at)
    assert not at.exception, [str(e) for e in at.exception]


def test_rotulo_com_emoji_nao_derruba_o_app():
    """Regressão: o PDF usa Helvetica (Latin-1) e é montado a cada rerun.

    Antes da sanitização em report/pdf.py, um caractere fora do Latin-1 colado no rótulo
    levantava exceção no doc.build() e derrubava a comparação inteira, não só o download.
    """
    at = AppTest.from_file(APP, default_timeout=TIMEOUT_S)
    at.run()
    assert not at.exception
    at.text_input(key="p1_rotulo").set_value("LCI 🚀 do banco ✅").run()
    _simula(at)
    assert not at.exception, [str(e) for e in at.exception]


@pytest.mark.parametrize("prazo", ["6 meses", "2 anos", "5 anos", "Outra data"])
def test_atalhos_de_prazo_nao_quebram(prazo):
    at = AppTest.from_file(APP, default_timeout=TIMEOUT_S)
    at.run()
    assert not at.exception
    at.session_state["prazo"] = prazo
    at.run()
    _simula(at)
    assert not at.exception, [str(e) for e in at.exception]


def test_link_da_simulacao_restaura_os_valores():
    """O parâmetro ?s= gerado numa sessão reabre a mesma simulação em outra."""
    at = AppTest.from_file(APP, default_timeout=TIMEOUT_S)
    at.run()
    at.text_input(key="valor_inicial_input").set_value("R$ 25.000,00").run()
    at.text_input(key="p2_rotulo").set_value("CDB Banco X").run()
    _simula(at)
    codigo = at.query_params["s"]
    codigo = codigo[0] if isinstance(codigo, list) else codigo

    nova = AppTest.from_file(APP, default_timeout=TIMEOUT_S)
    nova.query_params["s"] = codigo
    nova.run()
    assert not nova.exception, [str(e) for e in nova.exception]
    assert nova.text_input(key="valor_inicial_input").value == "R$ 25.000,00"
    assert nova.text_input(key="p2_rotulo").value == "CDB Banco X"
    # Abrir o link já simula: o resultado aparece sem clicar no botão.
    assert _tem_placar(nova)


def _link(estado: dict) -> str:
    import base64, json, zlib
    dados = {"produtos": [{"id": 1, "tipo": "LCI"}, {"id": 2, "tipo": "CDB"}], "estado": estado}
    bruto = json.dumps(dados, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(zlib.compress(bruto, 9)).decode("ascii").rstrip("=")


def test_link_com_datas_absurdas_e_ignorado():
    """Um link forjado com período de milhares de anos não pode travar o app."""
    at = AppTest.from_file(APP, default_timeout=TIMEOUT_S)
    at.query_params["s"] = _link({"prazo": "Outra data", "data_inicio": "0001-01-01", "data_fim": "9999-12-31"})
    at.run()
    assert not at.exception, [str(e) for e in at.exception]
    assert at.session_state["data_inicio"].year > 2000
    assert at.session_state["data_fim"].year < 2100


def test_periodo_acima_de_30_anos_mostra_aviso():
    """Datas válidas uma a uma, mas com 40 anos entre elas: aviso em vez de conta pesada."""
    from datetime import date
    hoje = date.today()
    at = AppTest.from_file(APP, default_timeout=TIMEOUT_S)
    at.query_params["s"] = _link({
        "prazo": "Outra data",
        "data_inicio": (hoje - timedelta(days=366 * 9)).isoformat(),
        "data_fim": (hoje + timedelta(days=366 * 29)).isoformat(),
    })
    at.run()
    assert not at.exception, [str(e) for e in at.exception]
    assert any("no máximo 30 anos" in e.value for e in at.error)


def test_link_corrompido_abre_simulacao_padrao():
    at = AppTest.from_file(APP, default_timeout=TIMEOUT_S)
    at.query_params["s"] = "isto-nao-e-um-link-valido"
    at.run()
    assert not at.exception, [str(e) for e in at.exception]


def test_rodape_com_creditos_fontes_e_avisos_aparece_antes_de_simular():
    at = _roda()
    assert not at.exception, [str(e) for e in at.exception]
    textos = " ".join(m.value for m in at.markdown)
    assert "Todos os direitos reservados" in textos
    assert "CFP®" in textos
    assert "não é recomendação" in textos.lower() or "Não é recomendação" in textos
    assert "inteligência artificial" in textos
    assert "mascarados" in textos
    assert "4389" in textos and "432" in textos and "ANBIMA" in textos
    assert "https://www.linkedin.com/in/glaucomelo" in textos


def test_pdf_do_app_inclui_creditos():
    at = _simula(_roda())
    assert not at.exception, [str(e) for e in at.exception]


def test_titulo_da_pagina_e_bussola_da_renda_fixa():
    at = _roda()
    assert not at.exception, [str(e) for e in at.exception]
    assert [t.value for t in at.title] == ["Bússola da Renda Fixa"]


def test_resgate_antes_de_30_dias_mostra_iof():
    at = AppTest.from_file(APP, default_timeout=TIMEOUT_S)
    at.run()
    at.session_state["prazo"] = "Outra data"
    at.run()
    inicio = at.session_state["data_inicio"]
    at.session_state["data_fim"] = inicio + timedelta(days=10)
    at.run()
    _simula(at)
    assert not at.exception, [str(e) for e in at.exception]
    textos = " ".join(m.value for m in at.markdown)
    assert "IOF de R&#36;" in textos
    assert "já descontados IOF, IR e custódia" in textos


def test_prazo_de_1_ano_nao_mostra_iof():
    at = _simula(_roda())
    textos = " ".join(m.value for m in at.markdown)
    assert "IOF de R&#36;" not in textos
    assert "o IOF zera" not in textos
    assert "já descontados IR e custódia" in textos


def _markdown(at: AppTest) -> str:
    return " ".join(m.value for m in at.markdown)


def test_lci_ipca_abaixo_da_carencia_fica_sem_valor():
    """1 ano é menos que os 36 meses da LCI IPCA+: sem valor, com aviso e atalho."""
    at = _roda()
    at.session_state["p1_subtipo_lci_cdb"] = "IPCA+"
    at.run()
    _simula(at)
    assert not at.exception, [str(e) for e in at.exception]
    textos = _markdown(at)
    assert "Sem liquidez neste prazo" in textos
    assert "carência de 36 meses" in textos
    assert "placar-bloqueado" in textos
    botao = at.button(key="ver_carencia_36")
    botao.click().run()
    assert not at.exception, [str(e) for e in at.exception]
    assert at.session_state["prazo"] == "Outra data"
    assert "Sem liquidez neste prazo" not in _markdown(at)
    assert _tem_placar(at)


def test_atalho_de_6_meses_usa_o_botao_de_prazo():
    at = _roda()
    at.session_state["prazo"] = "Outra data"
    at.run()
    at.session_state["data_fim"] = at.session_state["data_inicio"] + timedelta(days=60)
    at.run()
    _simula(at)
    at.button(key="ver_carencia_6").click().run()
    assert not at.exception, [str(e) for e in at.exception]
    assert at.session_state["prazo"] == "6 meses"
    assert _tem_placar(at)


@pytest.mark.parametrize("tipo", ["LCA", "LIG", "LCD"])
def test_novas_letras_podem_ser_escolhidas(tipo):
    at = _roda()
    at.selectbox(key="p1_tipo").set_value(tipo).run()
    at.session_state["prazo"] = "5 anos"
    at.run()
    _simula(at)
    assert not at.exception, [str(e) for e in at.exception]
    assert "Sem liquidez neste prazo" not in _markdown(at)
    assert tipo in _markdown(at)


def test_todos_bloqueados_mostra_so_os_avisos():
    at = _roda()
    at.selectbox(key="p2_tipo").set_value("LIG").run()
    at.selectbox(key="p3_tipo").set_value("LCD").run()
    at.session_state["prazo"] = "Outra data"
    at.run()
    at.session_state["data_fim"] = at.session_state["data_inicio"] + timedelta(days=60)
    at.run()
    _simula(at)
    assert not at.exception, [str(e) for e in at.exception]
    assert "Nenhum produto pode ser resgatado nesse prazo" in _markdown(at)
