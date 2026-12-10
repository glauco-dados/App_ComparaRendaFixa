"""O PDF é montado a cada rerun do app: não pode quebrar com rótulos livres nem com poucos produtos."""

from __future__ import annotations

import pandas as pd

from report.pdf import gerar_pdf_comparativo

RESUMO = {
    "valor_inicial": "R$ 100.000,00",
    "data_inicio": "03/12/2026",
    "data_fim": "03/12/2027",
    "du": "250",
    "dc": "365",
    "aliquota": "17,50%",
    "melhor": "Melhor alternativa pelo valor líquido: LCI 🚀 com R$ 112.404,80",
}

TABELA = pd.DataFrame(
    {
        "Produto": ["LCI 🚀 <b>", "CDB & cia"],
        "Taxa Bruta a.a.": ["12,51%", "13,90%"],
        "Rendimento Bruto": ["R$ 12.404,80", "R$ 13.782,41"],
        "IR": ["R$ 0,00", "R$ 2.411,92"],
        "Custódia B3": ["R$ 0,00", "R$ 0,00"],
        "Valor Líquido": ["R$ 112.404,80", "R$ 111.370,49"],
        "Taxa Líquida a.a.": ["12,51%", "11,47%"],
    }
)

PRODUTOS = [
    {
        "nome": "LCI 🚀 <b>", "cor": "#0B8A4E", "valor_liquido_fmt": "R$ 112.404,80",
        "diferenca_fmt": "R$ 0,00", "detalhe": "rendeu 12,40% no período",
        "rendimento_liquido": 12404.80, "rendimento_liquido_fmt": "R$ 12.404,80", "ir": 0.0, "custodia": 0.0,
    },
    {
        "nome": "CDB & cia", "cor": "#005CA9", "valor_liquido_fmt": "R$ 111.370,49",
        "diferenca_fmt": "R$ 1.034,31", "detalhe": "IR de R$ 2.411,92",
        "rendimento_liquido": 11370.49, "rendimento_liquido_fmt": "R$ 11.370,49", "ir": 2411.92, "custodia": 0.0,
    },
]

FAIXAS = [(0, 180, "22,50%", "até 180 dias"), (181, 360, "20,00%", "181 a 360 dias"),
          (361, 720, "17,50%", "361 a 720 dias"), (721, 10_000_000, "15,00%", "acima de 720 dias")]


def test_pdf_completo_com_rotulos_livres():
    pdf = gerar_pdf_comparativo(
        TABELA, RESUMO, produtos=PRODUTOS, explicacao=["A LCI 🚀 ganhou & pronto <x>"],
        faixas_ir=FAIXAS, texto_ir="Prazo de 365 dias.",
    )
    assert pdf.startswith(b"%PDF")


def test_pdf_sem_produtos_continua_no_formato_simples():
    assert gerar_pdf_comparativo(TABELA, RESUMO).startswith(b"%PDF")


def test_pdf_com_rendimento_zero_nao_divide_por_zero():
    zerados = [dict(p, rendimento_liquido=0.0, ir=0.0, custodia=0.0) for p in PRODUTOS]
    assert gerar_pdf_comparativo(TABELA, RESUMO, produtos=zerados, faixas_ir=FAIXAS).startswith(b"%PDF")


CREDITOS = {
    "direitos": "© 2026 Glauco Vinícius Andrade de Melo, CFP®. Todos os direitos reservados.",
    "linkedin": "https://www.linkedin.com/in/exemplo",
    "linkedin_rotulo": "LinkedIn",
    "fontes": [("CDI", "Banco Central, série 4389."), ("IR", "Tabela regressiva & cia <b>")],
    "aviso": "Simulação educativa. Não é recomendação de investimento.",
    "marca": "CFP® é marca registrada da FPSB, usada com autorização da Planejar.",
}


def test_pdf_com_creditos_fontes_e_link():
    pdf = gerar_pdf_comparativo(
        TABELA, RESUMO, produtos=PRODUTOS, explicacao=["x"], faixas_ir=FAIXAS,
        texto_ir="Prazo de 365 dias.", creditos=CREDITOS,
    )
    assert pdf.startswith(b"%PDF")
    assert b"linkedin.com/in/exemplo" in pdf  # anotação de link na página


def test_pdf_com_creditos_sem_linkedin_nao_quebra():
    sem_link = {**CREDITOS, "linkedin": ""}
    assert gerar_pdf_comparativo(TABELA, RESUMO, produtos=PRODUTOS, creditos=sem_link).startswith(b"%PDF")


def test_pdf_com_iof():
    produtos = [dict(p, iof=0.0) for p in PRODUTOS]
    produtos[1]["iof"] = 150.0
    tabela = TABELA.assign(IOF=["R$ 0,00", "R$ 150,00"])
    pdf = gerar_pdf_comparativo(
        tabela, dict(RESUMO, descontos="IOF, IR e custódia"), produtos=produtos,
        faixas_ir=FAIXAS, texto_ir="Prazo de 10 dias. Como o resgate é antes de 30 dias...",
    )
    assert pdf.startswith(b"%PDF")
