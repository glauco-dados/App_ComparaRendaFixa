"""Equivalência entre a custódia em forma fechada e a implementação original por laço.

Este é o teste que autoriza a troca de O(dias_du) por O(1) em `calcula_custodia_tesouro`.
A referência abaixo é cópia literal da versão anterior (app.py, pré-refatoração) e existe
só para comparação — não deve ser "corrigida" nem otimizada.
"""

from __future__ import annotations

import pytest

from core.calculos import calcula_custodia_tesouro
from core.calendario import DIAS_UTEIS_ANO


def custodia_por_laco(
    valor_inicial: float,
    taxa_aa: float,
    dias_du: int,
    taxa_custodia_aa: float,
    produto_tesouro: str,
    aplicar_isencao_selic_10k: bool,
) -> float:
    """Implementação original, O(dias_du). Referência de equivalência."""
    if dias_du <= 0 or taxa_custodia_aa <= 0 or valor_inicial <= 0:
        return 0.0

    taxa_dia = (1 + taxa_aa) ** (1 / DIAS_UTEIS_ANO) - 1
    saldo = valor_inicial
    custodia = 0.0

    for _ in range(dias_du):
        saldo *= 1 + taxa_dia
        base_custodia = saldo
        if produto_tesouro == "Tesouro Selic" and aplicar_isencao_selic_10k:
            base_custodia = max(saldo - 10_000, 0)
        custodia += base_custodia * (taxa_custodia_aa / DIAS_UTEIS_ANO)

    return custodia


# Valores escolhidos para cobrir os dois lados da fronteira de isenção de R$ 10 mil.
VALORES = [1_000.0, 9_999.0, 10_000.0, 10_001.0, 100_000.0]
# Inclui taxa negativa: a bisseção varre a partir de -0.50, e ali o saldo é DECRESCENTE,
# o que inverte a direção do cruzamento do limite de isenção.
TAXAS = [-0.20, 0.0, 0.05, 0.14, 0.30]
PRAZOS = [1, 21, 252, 2520]


@pytest.mark.parametrize("valor_inicial", VALORES)
@pytest.mark.parametrize("taxa_aa", TAXAS)
@pytest.mark.parametrize("dias_du", PRAZOS)
@pytest.mark.parametrize("isencao", [True, False])
def test_forma_fechada_bate_com_laco_tesouro_selic(valor_inicial, taxa_aa, dias_du, isencao):
    referencia = custodia_por_laco(
        valor_inicial, taxa_aa, dias_du, 0.002, "Tesouro Selic", isencao
    )
    obtido = calcula_custodia_tesouro(
        valor_inicial, taxa_aa, dias_du, 0.002, "Tesouro Selic", isencao
    )
    assert obtido == pytest.approx(referencia, rel=1e-9, abs=1e-9)


@pytest.mark.parametrize("valor_inicial", VALORES)
@pytest.mark.parametrize("taxa_aa", TAXAS)
@pytest.mark.parametrize("dias_du", PRAZOS)
@pytest.mark.parametrize("produto", ["Tesouro Prefixado", "Tesouro IPCA+"])
def test_forma_fechada_bate_com_laco_sem_isencao(valor_inicial, taxa_aa, dias_du, produto):
    """Prefixado e IPCA+ nunca têm isenção, mesmo com o checkbox marcado."""
    referencia = custodia_por_laco(valor_inicial, taxa_aa, dias_du, 0.002, produto, True)
    obtido = calcula_custodia_tesouro(valor_inicial, taxa_aa, dias_du, 0.002, produto, True)
    assert obtido == pytest.approx(referencia, rel=1e-9, abs=1e-9)


@pytest.mark.parametrize(
    "valor_inicial,taxa_aa,dias_du,taxa_custodia",
    [(0.0, 0.14, 252, 0.002), (100_000.0, 0.14, 0, 0.002), (100_000.0, 0.14, 252, 0.0)],
)
def test_casos_degenerados_retornam_zero(valor_inicial, taxa_aa, dias_du, taxa_custodia):
    assert (
        calcula_custodia_tesouro(
            valor_inicial, taxa_aa, dias_du, taxa_custodia, "Tesouro Selic", True
        )
        == 0.0
    )


def test_isencao_reduz_a_custodia():
    com = calcula_custodia_tesouro(100_000, 0.14, 252, 0.002, "Tesouro Selic", True)
    sem = calcula_custodia_tesouro(100_000, 0.14, 252, 0.002, "Tesouro Selic", False)
    assert com < sem


def test_valor_abaixo_do_limite_com_taxa_negativa_nunca_paga_custodia():
    """Saldo parte abaixo de R$ 10 mil e só encolhe: isento o período inteiro."""
    assert calcula_custodia_tesouro(5_000, -0.20, 252, 0.002, "Tesouro Selic", True) == 0.0
