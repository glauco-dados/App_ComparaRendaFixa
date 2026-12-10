"""IOF regressivo sobre resgates antes de 30 dias (Decreto 6.306/2007, art. 32)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from core.calculos import (
    IOF_REGRESSIVO,
    aliquota_iof,
    aliquota_ir,
    calcula_produto,
    taxa_bruta_por_taxa_liquida,
)
from core.calendario import CALENDARIO_PADRAO, dias_corridos, dias_uteis_bizdays
from core.serie import serie_temporal_valor_liquido

VALOR = 100_000.0
CUSTODIA = 0.002

# Tabela do anexo do decreto, digitada à parte da constante do código de propósito.
TABELA_DECRETO = {
    1: 96, 2: 93, 3: 90, 4: 86, 5: 83, 6: 80, 7: 76, 8: 73, 9: 70, 10: 66,
    11: 63, 12: 60, 13: 56, 14: 53, 15: 50, 16: 46, 17: 43, 18: 40, 19: 36, 20: 33,
    21: 30, 22: 26, 23: 23, 24: 20, 25: 16, 26: 13, 27: 10, 28: 6, 29: 3,
}


@pytest.mark.parametrize("dias,percentual", sorted(TABELA_DECRETO.items()))
def test_tabela_do_iof_bate_com_o_decreto(dias, percentual):
    assert aliquota_iof(dias) == pytest.approx(percentual / 100)


@pytest.mark.parametrize("dias", [30, 31, 180, 366, 3650])
def test_iof_zera_a_partir_de_30_dias(dias):
    assert aliquota_iof(dias) == 0.0


def test_tabela_tem_29_faixas_decrescentes():
    assert len(IOF_REGRESSIVO) == 29
    assert all(a > b for a, b in zip(IOF_REGRESSIVO, IOF_REGRESSIVO[1:]))


def test_ir_incide_sobre_o_rendimento_que_sobra_do_iof():
    """Exemplo do enunciado: R$ 100 de rendimento no 10º dia pagam R$ 66 de IOF e IR sobre R$ 34."""
    calc = calcula_produto("CDB", "CDB", VALOR, 0.14, 7, 10, CUSTODIA, "Tesouro Prefixado", True)
    rendimento = calc["Rendimento Bruto"]
    assert calc["IOF %"] == pytest.approx(0.66)
    assert calc["IOF"] == pytest.approx(rendimento * 0.66)
    assert calc["IR"] == pytest.approx(rendimento * 0.34 * aliquota_ir(10))
    assert calc["Valor Líquido"] == pytest.approx(VALOR + rendimento * 0.34 * (1 - 0.225))


def test_tesouro_tambem_paga_iof():
    calc = calcula_produto("TESOURO", "T", VALOR, 0.14, 4, 5, CUSTODIA, "Tesouro Selic", False)
    assert calc["IOF"] == pytest.approx(calc["Rendimento Bruto"] * 0.83)
    assert calc["Custódia B3"] > 0


def test_lci_nao_paga_iof():
    calc = calcula_produto("LCI", "LCI", VALOR, 0.12, 7, 10, CUSTODIA, "Tesouro Prefixado", True)
    assert calc["IOF"] == 0.0
    assert calc["Valor Líquido"] == pytest.approx(VALOR + calc["Rendimento Bruto"])


def test_sem_iof_com_30_dias_ou_mais():
    calc = calcula_produto("CDB", "CDB", VALOR, 0.14, 21, 30, CUSTODIA, "Tesouro Prefixado", True)
    assert calc["IOF"] == 0.0


@pytest.mark.parametrize("tipo", ["CDB", "TESOURO"])
@pytest.mark.parametrize("du,dc", [(1, 1), (7, 10), (20, 29)])
def test_ida_e_volta_taxa_bruta_liquida_com_iof(tipo, du, dc):
    subtipo = "Tesouro Selic" if tipo == "TESOURO" else "Tesouro Prefixado"
    alvo = 0.03
    bruta = taxa_bruta_por_taxa_liquida(tipo, alvo, VALOR, du, dc, CUSTODIA, subtipo, True)
    calc = calcula_produto(tipo, "x", VALOR, bruta, du, dc, CUSTODIA, subtipo, True)
    assert calc["Taxa Líquida a.a."] == pytest.approx(alvo, abs=1e-9)


@pytest.mark.parametrize("dias", [3, 10, 29, 30])
@pytest.mark.parametrize("tipo,subtipo", [("CDB", "CDI"), ("TESOURO", "Tesouro Selic")])
def test_grafico_termina_no_valor_liquido_com_iof(dias, tipo, subtipo):
    inicio = date(2026, 12, 1)
    fim = inicio + timedelta(days=dias)
    du = dias_uteis_bizdays(inicio, fim, CALENDARIO_PADRAO)
    dc = dias_corridos(inicio, fim)
    card = {"rotulo": "P", "tipo": tipo, "subtipo": subtipo, "taxa_aa": 0.14, "trajetoria": None}
    serie = serie_temporal_valor_liquido(VALOR, [card], inicio, fim, CALENDARIO_PADRAO, CUSTODIA, True)
    calc = calcula_produto(tipo, "P", VALOR, 0.14, du, dc, CUSTODIA, subtipo, True)
    assert serie.iloc[-1]["Valor Líquido"] == pytest.approx(calc["Valor Líquido"], rel=1e-12)
