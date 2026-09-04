"""Trajetória da Selic/CDI construída reunião a reunião do Copom."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from datetime import date, timedelta

from core.calculos import taxa_anual_equivalente
from core.calendario import DIAS_UTEIS_ANO, dias_uteis_no_periodo
from core.formato import pct_to_decimal

# Calendário oficial de reuniões do Copom (data da decisão = segundo dia da reunião),
# conforme divulgado pelo Banco Central. Cobre o horizonte conhecido no momento; períodos
# além da última data listada são estimados por ciclo de 45 dias.
CALENDARIO_COPOM_OFICIAL: list[date] = [
    date(2026, 1, 28), date(2026, 3, 18), date(2026, 4, 29), date(2026, 6, 17),
    date(2026, 8, 5), date(2026, 9, 16), date(2026, 11, 4), date(2026, 12, 9),
    date(2027, 1, 27), date(2027, 3, 17), date(2027, 4, 28), date(2027, 6, 16),
    date(2027, 8, 4), date(2027, 9, 22), date(2027, 10, 27), date(2027, 12, 8),
]
CICLO_COPOM_DIAS = 45

SPREAD_CDI_SELIC_PADRAO = -pct_to_decimal(0.10)  # CDI ~ Selic - 0,10 p.p.


@dataclass(frozen=True)
class Trajetoria:
    """Vetor de vigência de um índice: a partir de `datas[i]`, vale `niveis[i]`.

    Imutável e composta de tuplas de propósito: fica hashável, o que permite usá-la
    direto na chave de cache do Streamlit. A busca é binária (`bisect`) em vez da
    varredura linear anterior, que era O(reuniões) dentro do laço diário.
    """

    datas: tuple[date, ...]
    niveis: tuple[float, ...]

    def nivel_em(self, d: date) -> float:
        i = bisect_right(self.datas, d)
        return self.niveis[max(i - 1, 0)]

    @property
    def nivel_inicial(self) -> float:
        return self.niveis[0]


def calendario_copom_no_periodo(data_inicio: date, data_fim: date) -> list[tuple[date, bool]]:
    """Retorna [(data_da_decisao, é_data_oficial)] para reuniões em (data_inicio, data_fim]."""
    reunioes = [(d, True) for d in CALENDARIO_COPOM_OFICIAL if data_inicio < d <= data_fim]

    ultima_conhecida = CALENDARIO_COPOM_OFICIAL[-1]
    if data_fim > ultima_conhecida:
        proxima = ultima_conhecida + timedelta(days=CICLO_COPOM_DIAS)
        while proxima <= data_fim:
            if proxima > data_inicio:
                reunioes.append((proxima, False))
            proxima += timedelta(days=CICLO_COPOM_DIAS)

    return sorted(reunioes, key=lambda item: item[0])


def constroi_trajetoria(nivel_inicial: float, ajustes: list[tuple[date, float]]) -> Trajetoria:
    """`ajustes`: [(data_da_reuniao, delta_decimal)] ordenado por data.

    O novo nível passa a valer no dia seguinte à decisão do Copom.
    """
    datas: list[date] = [date.min]
    niveis: list[float] = [nivel_inicial]
    nivel = nivel_inicial
    for data_reuniao, delta in ajustes:
        nivel += delta
        datas.append(data_reuniao + timedelta(days=1))
        niveis.append(nivel)
    return Trajetoria(datas=tuple(datas), niveis=tuple(niveis))


def constroi_trajetoria_cdi(trajetoria_selic: Trajetoria, cdi_atual: float | None) -> Trajetoria:
    """Deriva a trajetória do CDI a partir da Selic, mantendo o spread atual entre elas.

    `cdi_atual` é recebido como argumento (e não buscado aqui dentro) para manter a
    função pura: uma chamada de rede escondida numa função de transformação a torna
    intestável e, pior, invisível para a chave de cache de quem a chama.
    """
    selic_atual = trajetoria_selic.nivel_inicial
    spread = (cdi_atual - selic_atual) if cdi_atual is not None else SPREAD_CDI_SELIC_PADRAO
    return Trajetoria(
        datas=trajetoria_selic.datas,
        niveis=tuple(n + spread for n in trajetoria_selic.niveis),
    )


def aplica_percentual(trajetoria: Trajetoria, percentual: float) -> Trajetoria:
    """Ex.: 110% do CDI ao longo de toda a trajetória."""
    return Trajetoria(
        datas=trajetoria.datas,
        niveis=tuple(n * percentual for n in trajetoria.niveis),
    )


def aplica_spread(trajetoria: Trajetoria, spread: float) -> Trajetoria:
    """Ex.: Selic + 0,0739% (ágio/deságio do Tesouro Selic)."""
    from core.calculos import taxa_composta

    return Trajetoria(
        datas=trajetoria.datas,
        niveis=tuple(taxa_composta(n, spread) for n in trajetoria.niveis),
    )


def retorno_termo(
    data_inicio: date,
    data_fim: date,
    calendario_nome: str,
    trajetoria: Trajetoria,
) -> float:
    """Compõe o retorno do período dia útil a dia útil, com o nível vigente em cada data."""
    fator = 1.0
    expoente = 1 / DIAS_UTEIS_ANO
    for d in dias_uteis_no_periodo(data_inicio, data_fim, calendario_nome):
        fator *= (1 + trajetoria.nivel_em(d)) ** expoente
    return fator - 1


def taxa_efetiva_da_trajetoria(
    data_inicio: date,
    data_fim: date,
    calendario_nome: str,
    trajetoria: Trajetoria,
    dias_du: int,
) -> float:
    """Taxa anual equivalente ao retorno acumulado pela trajetória no período."""
    retorno = retorno_termo(data_inicio, data_fim, calendario_nome, trajetoria)
    return taxa_anual_equivalente(retorno, dias_du)
