"""Carência (prazo mínimo) de LCI, LCA, LIG e LCD, conforme a tabela aprovada em 10/12/2026."""

from __future__ import annotations

from datetime import date

import pytest

from core.calculos import calcula_produto, taxa_bruta_por_taxa_liquida
from core.produtos import abaixo_da_carencia, carencia_meses, data_minima_resgate, eh_isento

TABELA_APROVADA = {
    ("LCI", "CDI"): 6, ("LCI", "Prefixado"): 6, ("LCI", "IPCA+"): 36,
    ("LCA", "CDI"): 6, ("LCA", "Prefixado"): 6, ("LCA", "IPCA+"): 12,
    ("LIG", "CDI"): 24, ("LIG", "Prefixado"): 24, ("LIG", "IPCA+"): 36,
    ("LCD", "CDI"): 12, ("LCD", "Prefixado"): 12, ("LCD", "IPCA+"): 12,
}


@pytest.mark.parametrize("chave,meses", sorted(TABELA_APROVADA.items()))
def test_carencia_bate_com_a_tabela_aprovada(chave, meses):
    assert carencia_meses(*chave) == meses


@pytest.mark.parametrize("tipo,indexador", [("CDB", "CDI"), ("TESOURO", "Tesouro Selic")])
def test_cdb_e_tesouro_nao_tem_carencia(tipo, indexador):
    assert carencia_meses(tipo, indexador) is None
    assert not abaixo_da_carencia(tipo, indexador, date(2026, 1, 1), date(2026, 1, 2))


@pytest.mark.parametrize("chave,meses", sorted(TABELA_APROVADA.items()))
def test_fronteira_da_carencia(chave, meses):
    """No dia exato do fim da carência o resgate é permitido; um dia antes, não."""
    inicio = date(2026, 12, 10)
    liberacao = data_minima_resgate(inicio, meses)
    assert not abaixo_da_carencia(*chave, inicio, liberacao)
    assert abaixo_da_carencia(*chave, inicio, date.fromordinal(liberacao.toordinal() - 1))


def test_meses_no_fim_do_mes():
    assert data_minima_resgate(date(2026, 8, 31), 6) == date(2027, 2, 28)


@pytest.mark.parametrize("tipo", ["LCI", "LCA", "LIG", "LCD"])
def test_letras_sao_isentas_de_ir_e_iof(tipo):
    assert eh_isento(tipo)
    calc = calcula_produto(tipo, tipo, 100_000.0, 0.12, 252, 366, 0.002, "Tesouro Prefixado", True)
    assert calc["IR"] == calc["IOF"] == calc["Custódia B3"] == 0.0
    assert calc["Taxa Líquida a.a."] == pytest.approx(0.12, rel=1e-12)
    assert taxa_bruta_por_taxa_liquida(tipo, 0.10, 100_000.0, 252, 366, 0.002, "Tesouro Prefixado", True) == 0.10
