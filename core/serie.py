"""Projeção dia a dia do valor líquido de resgate (série do gráfico)."""

from __future__ import annotations

from datetime import date
from typing import Any

import pandas as pd

from core.calculos import LIMITE_ISENCAO_CUSTODIA_SELIC, fator_iof_ir
from core.calendario import DIAS_UTEIS_ANO, dias_corridos, dias_uteis_no_periodo
from core.produtos import eh_isento


def serie_temporal_valor_liquido(
    valor_inicial: float,
    produtos_calc: list[dict[str, Any]],
    data_inicio: date,
    data_fim: date,
    calendario_nome: str,
    taxa_custodia_aa: float,
    aplicar_isencao_selic_10k: bool,
) -> pd.DataFrame:
    """Valor líquido de resgate projetado por dia útil, para o gráfico de evolução.

    `produtos_calc` é uma lista de dicts com as chaves: rotulo, tipo, taxa_aa e, para
    tipo TESOURO, subtipo. Quando o produto traz um `Trajetoria` na chave opcional
    "trajetoria", o fator diário sai do nível vigente na data em vez da taxa_aa fixa.

    Três mudanças de desempenho em relação à versão anterior:
      * os dias úteis vêm de uma única chamada ao bizdays, não de `isbizday()` por dia
        com conversão date -> ISO -> date;
      * as alíquotas de IR são pré-calculadas uma vez, não por produto por dia;
      * o DataFrame é montado por colunas, não por lista de dicts linha a linha.
    """
    dias = dias_uteis_no_periodo(data_inicio, data_fim, calendario_nome)
    taxa_dia_custodia = taxa_custodia_aa / DIAS_UTEIS_ANO
    expoente = 1 / DIAS_UTEIS_ANO

    # Fração do rendimento que sobra depois do IOF (até 30 dias) e do IR, por dia.
    fatores = [fator_iof_ir(dias_corridos(data_inicio, d)) for d in dias]

    col_data: list[date] = []
    col_produto: list[str] = []
    col_valor: list[float] = []

    for p in produtos_calc:
        rotulo = p["rotulo"]
        tipo = p["tipo"]
        trajetoria = p.get("trajetoria")
        eh_tesouro = tipo == "TESOURO"
        tem_isencao = (
            eh_tesouro and p.get("subtipo") == "Tesouro Selic" and aplicar_isencao_selic_10k
        )
        fator_fixo = None if trajetoria else (1 + p["taxa_aa"]) ** expoente

        # Ponto inicial: na data da aplicação o resgate líquido é o próprio principal.
        # Sem ele o gráfico começaria já com um dia de rendimento acumulado.
        col_data.append(data_inicio)
        col_produto.append(rotulo)
        col_valor.append(valor_inicial)

        saldo = valor_inicial
        custodia_acumulada = 0.0

        for d, fator_imposto in zip(dias, fatores):
            fator = (1 + trajetoria.nivel_em(d)) ** expoente if trajetoria else fator_fixo
            saldo *= fator

            if eh_tesouro:
                base = max(saldo - LIMITE_ISENCAO_CUSTODIA_SELIC, 0.0) if tem_isencao else saldo
                custodia_acumulada += base * taxa_dia_custodia

            if eh_isento(tipo):
                valor_liquido = saldo
            else:
                rendimento = saldo - valor_inicial
                valor_liquido = valor_inicial + (
                    rendimento * fator_imposto if rendimento > 0 else rendimento
                )
                if eh_tesouro:
                    valor_liquido -= custodia_acumulada

            col_data.append(d)
            col_produto.append(rotulo)
            col_valor.append(valor_liquido)

    return pd.DataFrame(
        {"Data": col_data, "Produto": col_produto, "Valor Líquido": col_valor}
    )
