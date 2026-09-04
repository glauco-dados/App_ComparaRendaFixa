"""Testes das regras de cálculo puras."""

from __future__ import annotations

import pytest

from core.calculos import (
    acumula_taxa,
    aliquota_ir,
    calcula_produto,
    percentual_sobre_indice,
    spread_sobre_indice,
    taxa_anual_equivalente,
    taxa_bruta_por_taxa_liquida,
    taxa_composta,
)

VALOR = 100_000.0
CUSTODIA = 0.002


@pytest.mark.parametrize(
    "dias,esperado",
    [
        (0, 0.225),
        (1, 0.225),
        (180, 0.225),
        (181, 0.200),
        (360, 0.200),
        (361, 0.175),
        (720, 0.175),
        (721, 0.150),
        (3650, 0.150),
    ],
)
def test_fronteiras_da_tabela_de_ir(dias, esperado):
    """Pega o erro clássico de `<` no lugar de `<=` nos limites da tabela regressiva."""
    assert aliquota_ir(dias) == esperado


def test_acumula_taxa_e_anualizacao_sao_inversas():
    taxa = 0.1425
    for du in (1, 21, 252, 504, 2520):
        assert taxa_anual_equivalente(acumula_taxa(taxa, du), du) == pytest.approx(taxa, rel=1e-12)


def test_periodo_nulo_nao_rende():
    assert acumula_taxa(0.14, 0) == 0.0
    assert taxa_anual_equivalente(0.05, 0) == 0.0


def test_taxa_composta_e_spread_sao_inversas():
    total = taxa_composta(0.06, 0.045)
    assert spread_sobre_indice(total, 0.045) == pytest.approx(0.06, rel=1e-12)


def test_percentual_sobre_indice_com_indice_zero_nao_estoura():
    assert percentual_sobre_indice(0.10, 0.0) == 0.0


def test_lci_nao_paga_ir_nem_custodia():
    calc = calcula_produto("LCI", "LCI", VALOR, 0.12, 252, 366, CUSTODIA, "Tesouro Prefixado", True)
    assert calc["IR"] == 0.0
    assert calc["Custódia B3"] == 0.0
    assert calc["Taxa Líquida a.a."] == pytest.approx(0.12, rel=1e-12)


def test_tesouro_paga_ir_e_custodia():
    calc = calcula_produto("TESOURO", "T", VALOR, 0.14, 252, 366, CUSTODIA, "Tesouro Prefixado", True)
    assert calc["IR"] > 0
    assert calc["Custódia B3"] > 0
    assert calc["Valor Líquido"] < calc["Valor Bruto"]


@pytest.mark.parametrize("tipo", ["LCI", "CDB", "TESOURO"])
@pytest.mark.parametrize("taxa_liquida", [0.02, 0.05, 0.10, 0.1425, 0.20])
@pytest.mark.parametrize("du,dc", [(21, 30), (252, 366), (504, 730), (2520, 3650)])
def test_ida_e_volta_taxa_bruta_liquida(tipo, taxa_liquida, du, dc):
    """Invariante central: bruta -> líquida -> bruta tem que fechar.

    Amarra as duas metades do app uma contra a outra. Se a bisseção do Tesouro, a
    inversão do IR do CDB ou a custódia divergirem do cálculo direto, isto quebra.

    Também é o teste que justifica ITERACOES_BISSECAO = 60: a tolerância abaixo só é
    atingida se a bisseção convergiu.
    """
    subtipo = "Tesouro Selic" if tipo == "TESOURO" else "Tesouro Prefixado"
    bruta = taxa_bruta_por_taxa_liquida(
        tipo, taxa_liquida, VALOR, du, dc, CUSTODIA, subtipo, True
    )
    calc = calcula_produto(tipo, "x", VALOR, bruta, du, dc, CUSTODIA, subtipo, True)
    assert calc["Taxa Líquida a.a."] == pytest.approx(taxa_liquida, abs=1e-9)


def test_bisseção_converge_com_60_iteracoes():
    """Guarda explícita: se alguém reduzir ITERACOES_BISSECAO, este teste acusa."""
    from core.calculos import ITERACOES_BISSECAO, LIMITE_INFERIOR_BISSECAO, LIMITE_SUPERIOR_BISSECAO

    largura = LIMITE_SUPERIOR_BISSECAO - LIMITE_INFERIOR_BISSECAO
    incerteza_final = largura / (2**ITERACOES_BISSECAO)
    assert incerteza_final < 1e-15
