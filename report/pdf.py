"""Relatório comparativo em PDF (ReportLab)."""

from __future__ import annotations

from io import BytesIO
from xml.sax.saxutils import escape

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def _sanitiza(texto: object) -> str:
    """Reduz o texto ao subconjunto que a Helvetica cobre.

    A Helvetica (fonte base do ReportLab) só cobre Latin-1, e caracteres fora disso
    derrubam `doc.build()`. Como o rótulo de cada oferta é texto livre editável pelo
    usuário e o PDF era montado a cada rerun, um emoji colado no rótulo derrubava o app
    inteiro — não só o download. Acentuação portuguesa cabe em Latin-1 e passa intacta.
    """
    return str(texto).encode("latin-1", errors="replace").decode("latin-1")


def _paragrafo(texto: object) -> str:
    """Sanitiza e escapa & < > — o Paragraph do ReportLab interpreta marcação XML."""
    return escape(_sanitiza(texto))


def gerar_pdf_comparativo(tabela_exibicao: pd.DataFrame, resumo: dict[str, str]) -> bytes:
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=landscape(A4), title="Comparativo LCI x CDB x Tesouro"
    )
    estilos = getSampleStyleSheet()

    cabecalho = " &nbsp;|&nbsp; ".join(
        [
            f"Valor inicial: {_paragrafo(resumo['valor_inicial'])}",
            f"Aplicação: {_paragrafo(resumo['data_inicio'])}",
            f"Vencimento: {_paragrafo(resumo['data_fim'])}",
            f"Dias úteis: {_paragrafo(resumo['du'])}",
            f"Dias corridos: {_paragrafo(resumo['dc'])}",
            f"Alíquota IR: {_paragrafo(resumo['aliquota'])}",
        ]
    )

    elementos = [
        Paragraph("Comparador LCI x CDB x Tesouro Direto", estilos["Title"]),
        Paragraph(cabecalho, estilos["Normal"]),
        Spacer(1, 14),
    ]

    dados_tabela = [[_sanitiza(c) for c in tabela_exibicao.columns]]
    dados_tabela += [[_sanitiza(v) for v in linha] for linha in tabela_exibicao.values.tolist()]

    tabela = Table(dados_tabela, repeatRows=1)
    tabela.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f2937")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f3f4f6")]),
                ("ALIGN", (1, 0), (-1, -1), "CENTER"),
            ]
        )
    )
    elementos.append(tabela)
    elementos.append(Spacer(1, 14))
    elementos.append(Paragraph(_paragrafo(resumo["melhor"]), estilos["Normal"]))

    doc.build(elementos)
    return buffer.getvalue()
