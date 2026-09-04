"""Calendário financeiro (bizdays) e contagem de prazos.

Usa `functools.lru_cache` em vez de `st.cache_resource` de propósito: o objeto Calendar
é um singleton de processo em ambos os casos, e o lru_cache mantém este módulo livre de
Streamlit — o que permite testá-lo fora do runtime.
"""

from __future__ import annotations

from datetime import date
from functools import lru_cache

from bizdays import Calendar

DIAS_UTEIS_ANO = 252
CALENDARIO_PADRAO = "ANBIMA"


@lru_cache(maxsize=8)
def carrega_calendario(nome_calendario: str) -> Calendar:
    return Calendar.load(nome_calendario)


def data_iso(d: date) -> str:
    return d.isoformat()


def _para_date(valor: object) -> date:
    """bizdays pode devolver `date` ou string ISO conforme a versão."""
    if isinstance(valor, date):
        return valor
    return date.fromisoformat(str(valor)[:10])


def dias_uteis_bizdays(data_inicio: date, data_fim: date, nome_calendario: str) -> int:
    if data_fim <= data_inicio:
        return 0
    cal = carrega_calendario(nome_calendario)
    return int(cal.bizdays(data_iso(data_inicio), data_iso(data_fim)))


def dias_corridos(data_inicio: date, data_fim: date) -> int:
    return max((data_fim - data_inicio).days, 0)


def dias_uteis_no_periodo(data_inicio: date, data_fim: date, nome_calendario: str) -> list[date]:
    """Datas de acumulação de juros, em quantidade EXATAMENTE igual a `dias_uteis_bizdays`.

    `Calendar.seq()` devolve o intervalo fechado [inicio, fim]; `Calendar.bizdays()` conta o
    intervalo semiaberto. Sem o corte final abaixo, o laço diário acumularia juros num dia
    útil a mais do que a base DU usada em `acumula_taxa()` — e o último ponto do gráfico não
    fecharia com o "Valor Líquido" exibido no card. Manter as duas contagens amarradas por
    construção é o que garante essa consistência (ver tests/test_serie.py).

    Uma única chamada ao bizdays substitui N chamadas a `isbizday()` com conversão
    date -> ISO -> date a cada dia do período.
    """
    du = dias_uteis_bizdays(data_inicio, data_fim, nome_calendario)
    if du <= 0:
        return []
    cal = carrega_calendario(nome_calendario)
    sequencia = [_para_date(d) for d in cal.seq(data_iso(data_inicio), data_iso(data_fim))]
    return sequencia[-du:]
