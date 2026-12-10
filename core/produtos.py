"""Produtos bancários isentos de IR (LCI, LCA, LIG e LCD) e seus prazos mínimos (carência).

Tabela revisada e aprovada pelo Glauco em 10/12/2026. Base legal:
  * LCI: Lei 10.931/2004, arts. 12 e 13; Res. CMN 4.410/2015, art. 4º (red. Res. 5.119/2024 e
    5.215/2025). IPCA+ fica em 36 meses mesmo com atualização anual (decisão do projeto).
  * LCA: Lei 11.076/2004, art. 27; Res. CMN 5.006/2022, art. 2º.
  * LIG: Res. CMN 5.001/2022, arts. 6º a 8º e 10 (prazo médio mínimo de 24 meses e vencimento
    antecipado vedado; atualização mensal por índice de preços exige 36 meses).
  * LCD: Lei 14.937/2024; Res. CMN 5.169/2024, arts. 3º, 4º e 8º.

Funções puras: nada aqui depende de Streamlit.
"""

from __future__ import annotations

from datetime import date

import pandas as pd

# Isentos de IR para pessoa física (LCD: alíquota zero). Também ficam fora do IOF de
# 30 dias, porque a carência impede o resgate nesse prazo.
TIPOS_ISENTOS: tuple[str, ...] = ("LCI", "LCA", "LIG", "LCD")

CARENCIA_MESES: dict[str, dict[str, int]] = {
    "LCI": {"CDI": 6, "Prefixado": 6, "IPCA+": 36},
    "LCA": {"CDI": 6, "Prefixado": 6, "IPCA+": 12},
    "LIG": {"CDI": 24, "Prefixado": 24, "IPCA+": 36},
    "LCD": {"CDI": 12, "Prefixado": 12, "IPCA+": 12},
}


def eh_isento(tipo: str) -> bool:
    return tipo.upper().strip() in TIPOS_ISENTOS


def carencia_meses(tipo: str, indexador: str | None) -> int | None:
    """Prazo mínimo em meses, ou None quando o produto não tem carência legal."""
    return CARENCIA_MESES.get(tipo.upper().strip(), {}).get(indexador or "")


def data_minima_resgate(data_inicio: date, meses: int) -> date:
    return (pd.Timestamp(data_inicio) + pd.DateOffset(months=meses)).date()


def abaixo_da_carencia(tipo: str, indexador: str | None, data_inicio: date, data_fim: date) -> bool:
    """True quando o resgate simulado cai antes do fim da carência do produto."""
    meses = carencia_meses(tipo, indexador)
    if meses is None:
        return False
    return data_fim < data_minima_resgate(data_inicio, meses)
