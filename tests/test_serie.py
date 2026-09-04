"""Consistência entre a série do gráfico, a contagem de dias úteis e o card de resultado."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from core.calculos import calcula_produto
from core.calendario import CALENDARIO_PADRAO, dias_corridos, dias_uteis_bizdays, dias_uteis_no_periodo
from core.copom import Trajetoria, constroi_trajetoria, retorno_termo, taxa_efetiva_da_trajetoria
from core.serie import serie_temporal_valor_liquido

INICIO = date(2026, 9, 4)
FIM = date(2027, 9, 6)
VALOR = 100_000.0
CUSTODIA = 0.002


def test_quantidade_de_dias_uteis_bate_com_a_base_du():
    """O laço diário precisa acumular juros em EXATAMENTE DU dias.

    `Calendar.seq()` devolve o intervalo fechado e `Calendar.bizdays()` o semiaberto.
    Sem o alinhamento em `dias_uteis_no_periodo`, o gráfico acumularia um dia útil a
    mais do que `acumula_taxa(taxa, DU)` e as duas telas não fechariam.
    """
    du = dias_uteis_bizdays(INICIO, FIM, CALENDARIO_PADRAO)
    dias = dias_uteis_no_periodo(INICIO, FIM, CALENDARIO_PADRAO)
    assert len(dias) == du
    assert dias == sorted(dias)
    assert dias[-1] <= FIM


def test_periodo_invertido_ou_nulo_devolve_lista_vazia():
    assert dias_uteis_no_periodo(FIM, INICIO, CALENDARIO_PADRAO) == []
    assert dias_uteis_no_periodo(INICIO, INICIO, CALENDARIO_PADRAO) == []


@pytest.mark.parametrize(
    "tipo,subtipo,taxa",
    [
        ("LCI", "CDI", 0.12),
        ("CDB", "CDI", 0.14),
        ("TESOURO", "Tesouro Prefixado", 0.14),
        ("TESOURO", "Tesouro Selic", 0.1425),
    ],
)
def test_serie_termina_no_valor_liquido_do_card(tipo, subtipo, taxa):
    """O último ponto do gráfico tem que ser o "Valor Líquido" exibido no card.

    Amarra `serie_temporal_valor_liquido` a `calcula_produto`. Qualquer divergência de
    convenção de dias úteis, de base de IR ou de custódia aparece aqui.
    """
    du = dias_uteis_bizdays(INICIO, FIM, CALENDARIO_PADRAO)
    dc = dias_corridos(INICIO, FIM)

    card = {"rotulo": "P", "tipo": tipo, "subtipo": subtipo, "taxa_aa": taxa, "trajetoria": None}
    serie = serie_temporal_valor_liquido(
        VALOR, [card], INICIO, FIM, CALENDARIO_PADRAO, CUSTODIA, True
    )
    calc = calcula_produto(tipo, "P", VALOR, taxa, du, dc, CUSTODIA, subtipo, True)

    assert serie.iloc[-1]["Valor Líquido"] == pytest.approx(calc["Valor Líquido"], rel=1e-9)


def test_serie_comeca_no_principal():
    card = {"rotulo": "P", "tipo": "CDB", "subtipo": "CDI", "taxa_aa": 0.14, "trajetoria": None}
    serie = serie_temporal_valor_liquido(
        VALOR, [card], INICIO, FIM, CALENDARIO_PADRAO, CUSTODIA, True
    )
    primeira = serie.iloc[0]
    assert primeira["Data"] == INICIO
    assert primeira["Valor Líquido"] == pytest.approx(VALOR)


def test_serie_tem_um_ponto_inicial_mais_du_por_produto():
    du = dias_uteis_bizdays(INICIO, FIM, CALENDARIO_PADRAO)
    cards = [
        {"rotulo": "A", "tipo": "LCI", "subtipo": "CDI", "taxa_aa": 0.12, "trajetoria": None},
        {"rotulo": "B", "tipo": "CDB", "subtipo": "CDI", "taxa_aa": 0.14, "trajetoria": None},
    ]
    serie = serie_temporal_valor_liquido(
        VALOR, cards, INICIO, FIM, CALENDARIO_PADRAO, CUSTODIA, True
    )
    assert len(serie) == 2 * (du + 1)
    assert set(serie["Produto"]) == {"A", "B"}


# =========================================================
# Trajetória Copom
# =========================================================
def test_trajetoria_sem_ajustes_equivale_a_taxa_constante():
    du = dias_uteis_bizdays(INICIO, FIM, CALENDARIO_PADRAO)
    trajetoria = constroi_trajetoria(0.14, [])
    efetiva = taxa_efetiva_da_trajetoria(INICIO, FIM, CALENDARIO_PADRAO, trajetoria, du)
    assert efetiva == pytest.approx(0.14, rel=1e-9)


def test_nivel_em_respeita_a_vigencia_no_dia_seguinte_a_reuniao():
    reuniao = date(2026, 11, 4)
    trajetoria = constroi_trajetoria(0.14, [(reuniao, -0.0025)])
    assert trajetoria.nivel_em(reuniao) == pytest.approx(0.14)
    assert trajetoria.nivel_em(reuniao + timedelta(days=1)) == pytest.approx(0.1375)


def test_corte_de_juros_reduz_o_retorno_acumulado():
    plana = constroi_trajetoria(0.14, [])
    cortada = constroi_trajetoria(0.14, [(date(2026, 11, 4), -0.01)])
    assert retorno_termo(INICIO, FIM, CALENDARIO_PADRAO, cortada) < retorno_termo(
        INICIO, FIM, CALENDARIO_PADRAO, plana
    )


def test_trajetoria_e_hashavel_para_uso_em_cache():
    """A dataclass é frozen e composta de tuplas justamente para servir de chave de cache."""
    trajetoria = constroi_trajetoria(0.14, [(date(2026, 11, 4), -0.0025)])
    assert isinstance(hash(trajetoria), int)
    assert trajetoria == Trajetoria(datas=trajetoria.datas, niveis=trajetoria.niveis)
