"""Regras de cálculo de renda fixa. Funções puras, testáveis sem Streamlit."""

from __future__ import annotations

import math
from typing import Any

from core.calendario import DIAS_UTEIS_ANO
from core.produtos import eh_isento

IR_REGRESSIVO: list[tuple[int, float]] = [
    (180, 0.225),
    (360, 0.200),
    (720, 0.175),
    (10_000_000, 0.150),
]

# IOF regressivo sobre o rendimento de resgates feitos antes de 30 dias corridos
# (Decreto 6.306/2007, art. 32, e seu anexo). Índice = dias corridos (1 a 29);
# de 30 dias em diante a alíquota é zero.
IOF_REGRESSIVO: tuple[float, ...] = (
    0.96, 0.93, 0.90, 0.86, 0.83, 0.80, 0.76, 0.73, 0.70, 0.66,
    0.63, 0.60, 0.56, 0.53, 0.50, 0.46, 0.43, 0.40, 0.36, 0.33,
    0.30, 0.26, 0.23, 0.20, 0.16, 0.13, 0.10, 0.06, 0.03,
)
DIAS_ISENCAO_IOF = 30

LIMITE_ISENCAO_CUSTODIA_SELIC = 10_000.0

# A bisseção varre o intervalo [-0.50, 2.00], de largura 2,5. Após 60 iterações a
# incerteza é 2,5/2^60 ~= 2e-18, muito abaixo da resolução do float64 — as iterações
# seguintes não movem nenhum bit. O valor antigo (120) dobrava o custo à toa.
ITERACOES_BISSECAO = 60
LIMITE_INFERIOR_BISSECAO = -0.50
LIMITE_SUPERIOR_BISSECAO = 2.00


def aliquota_ir(dias_dc: int) -> float:
    for limite, aliquota in IR_REGRESSIVO:
        if dias_dc <= limite:
            return aliquota
    return 0.15


def aliquota_iof(dias_dc: int) -> float:
    """Alíquota do IOF sobre o rendimento pelo número de dias corridos da aplicação.

    Resgate no mesmo dia (0 dias) não tem rendimento, então a alíquota não importa;
    devolve a do 1º dia por coerência com a tabela.
    """
    if dias_dc >= DIAS_ISENCAO_IOF:
        return 0.0
    return IOF_REGRESSIVO[max(dias_dc, 1) - 1]


def fator_iof_ir(dias_dc: int) -> float:
    """Fração do rendimento bruto que sobra depois do IOF e do IR.

    O IOF incide primeiro sobre o rendimento; o IR incide sobre o que sobra dele.
    """
    return (1 - aliquota_iof(dias_dc)) * (1 - aliquota_ir(dias_dc))


def acumula_taxa(taxa_aa: float, dias_du: int) -> float:
    if dias_du <= 0:
        return 0.0
    return (1 + taxa_aa) ** (dias_du / DIAS_UTEIS_ANO) - 1


def taxa_anual_equivalente(retorno_periodo: float, dias_du: int) -> float:
    if dias_du <= 0:
        return 0.0
    return (1 + retorno_periodo) ** (DIAS_UTEIS_ANO / dias_du) - 1


def taxa_composta(taxa_a: float, taxa_b: float) -> float:
    """Compõe duas taxas anuais decimais, ex.: Selic + spread, ou Prefixado + IPCA."""
    return (1 + taxa_a) * (1 + taxa_b) - 1


def spread_sobre_indice(taxa_total_aa: float, indice_aa: float) -> float:
    """Taxa adicional decimal tal que (1 + indice) * (1 + spread) - 1 = taxa_total."""
    return (1 + taxa_total_aa) / (1 + indice_aa) - 1


def percentual_sobre_indice(taxa_total_aa: float, indice_aa: float) -> float:
    """Percentual decimal do índice equivalente a uma taxa total (ex.: 1.12 = 112% do CDI)."""
    if indice_aa == 0:
        return 0.0
    return taxa_total_aa / indice_aa


# =========================================================
# Custódia B3
# =========================================================
def _soma_geometrica(v: float, g: float, i_ini: int, i_fim: int) -> float:
    """Soma_{i=i_ini}^{i_fim} de v*g^i, com g > 0. Zero quando o intervalo é vazio."""
    n = i_fim - i_ini + 1
    if n <= 0:
        return 0.0
    if g == 1.0:
        return v * n
    return v * g**i_ini * (g**n - 1) / (g - 1)


def calcula_custodia_tesouro(
    valor_inicial: float,
    taxa_aa: float,
    dias_du: int,
    taxa_custodia_aa: float,
    produto_tesouro: str,
    aplicar_isencao_selic_10k: bool,
) -> float:
    """Custódia B3 provisionada pró-rata diária, em forma fechada.

    O saldo diário `V*g^i` é uma progressão geométrica, então a soma tem fórmula direta e
    não precisa de laço: O(1) no lugar de O(dias_du). Isso importa porque
    `taxa_bruta_por_taxa_liquida` chama esta função dezenas de vezes por bisseção.

    Com a isenção do Tesouro Selic a base é `max(saldo - 10.000, 0)`. Como o saldo é
    monótono em i, os dias tributados formam sempre um intervalo contíguo, localizado por
    logaritmo. O ramo `g < 1` não é hipotético: a bisseção avalia taxas negativas, e ali o
    saldo é decrescente — o cruzamento do limite acontece na direção oposta.

    Equivalência com a implementação anterior (laço) é verificada em
    tests/test_custodia.py sobre 200 combinações de parâmetros.
    """
    if dias_du <= 0 or taxa_custodia_aa <= 0 or valor_inicial <= 0:
        return 0.0

    g = (1 + taxa_aa) ** (1 / DIAS_UTEIS_ANO)  # fator diário
    taxa_dia_custodia = taxa_custodia_aa / DIAS_UTEIS_ANO

    tem_isencao = produto_tesouro == "Tesouro Selic" and aplicar_isencao_selic_10k
    if not tem_isencao:
        return _soma_geometrica(valor_inicial, g, 1, dias_du) * taxa_dia_custodia

    limite = LIMITE_ISENCAO_CUSTODIA_SELIC
    if g == 1.0:
        return dias_du * max(valor_inicial - limite, 0.0) * taxa_dia_custodia

    # i real onde V*g^i cruza o limite de isenção
    i_cruz = math.log(limite / valor_inicial) / math.log(g)
    if g > 1:  # saldo cresce: tributa do cruzamento até o fim
        i_ini, i_fim = max(1, math.floor(i_cruz) + 1), dias_du
    else:  # saldo encolhe: tributa do início até o cruzamento
        i_ini, i_fim = 1, min(dias_du, math.ceil(i_cruz) - 1)

    n_tributados = max(i_fim - i_ini + 1, 0)
    base = _soma_geometrica(valor_inicial, g, i_ini, i_fim) - limite * n_tributados
    return max(base, 0.0) * taxa_dia_custodia


# =========================================================
# Produto e inversão de taxa
# =========================================================
def calcula_produto(
    tipo: str,
    rotulo: str,
    valor_inicial: float,
    taxa_aa: float,
    dias_du: int,
    dias_dc: int,
    taxa_custodia_aa: float,
    produto_tesouro: str,
    aplicar_isencao_selic_10k: bool,
) -> dict[str, Any]:
    tipo = tipo.upper().strip()
    retorno_bruto = acumula_taxa(taxa_aa, dias_du)
    valor_bruto = valor_inicial * (1 + retorno_bruto)
    rendimento_bruto = valor_bruto - valor_inicial

    iof = 0.0
    aliquota_iof_ = 0.0
    ir = 0.0
    custodia = 0.0
    aliquota = 0.0

    # LCI, LCA, LIG e LCD ficam fora do IR (isentas para pessoa física) e do IOF: a carência
    # mínima (6 meses ou mais) impede o resgate antes de 30 dias.
    if tipo in {"CDB", "TESOURO"}:
        aliquota_iof_ = aliquota_iof(dias_dc)
        iof = max(rendimento_bruto, 0.0) * aliquota_iof_
        aliquota = aliquota_ir(dias_dc)
        ir = (rendimento_bruto - iof) * aliquota

    if tipo == "TESOURO":
        custodia = calcula_custodia_tesouro(
            valor_inicial=valor_inicial,
            taxa_aa=taxa_aa,
            dias_du=dias_du,
            taxa_custodia_aa=taxa_custodia_aa,
            produto_tesouro=produto_tesouro,
            aplicar_isencao_selic_10k=aplicar_isencao_selic_10k,
        )

    valor_liquido = valor_bruto - iof - ir - custodia
    rendimento_liquido = valor_liquido - valor_inicial
    retorno_liquido_periodo = rendimento_liquido / valor_inicial if valor_inicial else 0.0
    taxa_liquida_aa = taxa_anual_equivalente(retorno_liquido_periodo, dias_du)

    return {
        "Produto": rotulo,
        "Taxa Bruta a.a.": taxa_aa,
        "Valor Bruto": valor_bruto,
        "Rendimento Bruto": rendimento_bruto,
        "IOF": iof,
        "IOF %": aliquota_iof_,
        "IR": ir,
        "IR %": aliquota,
        "Custódia B3": custodia,
        "Valor Líquido": valor_liquido,
        "Rendimento Líquido": rendimento_liquido,
        "Taxa Líquida a.a.": taxa_liquida_aa,
    }


def taxa_bruta_por_taxa_liquida(
    tipo: str,
    taxa_liquida_aa: float,
    valor_inicial: float,
    dias_du: int,
    dias_dc: int,
    taxa_custodia_aa: float,
    produto_tesouro: str,
    aplicar_isencao_selic_10k: bool,
) -> float:
    tipo = tipo.upper().strip()

    if eh_isento(tipo):
        return taxa_liquida_aa

    if tipo == "CDB":
        retorno_liq_periodo = acumula_taxa(taxa_liquida_aa, dias_du)
        retorno_bruto_periodo = retorno_liq_periodo / fator_iof_ir(dias_dc)
        return taxa_anual_equivalente(retorno_bruto_periodo, dias_du)

    baixo, alto = LIMITE_INFERIOR_BISSECAO, LIMITE_SUPERIOR_BISSECAO
    for _ in range(ITERACOES_BISSECAO):
        meio = (baixo + alto) / 2
        calc = calcula_produto(
            tipo="TESOURO",
            rotulo=produto_tesouro,
            valor_inicial=valor_inicial,
            taxa_aa=meio,
            dias_du=dias_du,
            dias_dc=dias_dc,
            taxa_custodia_aa=taxa_custodia_aa,
            produto_tesouro=produto_tesouro,
            aplicar_isencao_selic_10k=aplicar_isencao_selic_10k,
        )
        if calc["Taxa Líquida a.a."] < taxa_liquida_aa:
            baixo = meio
        else:
            alto = meio
    return (baixo + alto) / 2
