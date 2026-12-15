"""Relatório comparativo em PDF (ReportLab), com a mesma identidade visual do site.

O módulo só desenha: recebe números e textos já calculados e formatados pelo app.
Nada aqui participa de cálculo financeiro.
"""

from __future__ import annotations

from datetime import date
from io import BytesIO
from typing import Any, Sequence
from xml.sax.saxutils import escape

import pandas as pd
from reportlab.graphics.shapes import Drawing, Line, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

# Mesma paleta do site (app.py, ESTILO_GLOBAL)
TINTA = colors.HexColor("#17233B")
TINTA_SUAVE = colors.HexColor("#5B6475")
NEVOA = colors.HexColor("#EEF3F7")
LINHA = colors.HexColor("#D9E1EA")
COR_IR = colors.HexColor("#C4473A")
COR_IOF = colors.HexColor("#7A2335")
COR_CUSTODIA = colors.HexColor("#E2A33B")
MARCADOR = colors.HexColor("#F2B33D")

LARGURA_PAGINA, ALTURA_PAGINA = A4
MARGEM = 16 * mm
LARGURA_UTIL = LARGURA_PAGINA - 2 * MARGEM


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


def _estilo(nome: str, **kwargs: Any) -> ParagraphStyle:
    base = dict(fontName="Helvetica", fontSize=9.5, leading=13, textColor=TINTA)
    base.update(kwargs)
    return ParagraphStyle(nome, **base)


E_TITULO = _estilo("titulo", fontName="Helvetica-Bold", fontSize=20, leading=24)
E_SUBTITULO = _estilo("subtitulo", fontSize=9, leading=12, textColor=TINTA_SUAVE)
E_SECAO = _estilo("secao", fontName="Helvetica-Bold", fontSize=12.5, leading=16, spaceBefore=4, keepWithNext=1)
E_TEXTO = _estilo("texto")
E_SUAVE = _estilo("suave", fontSize=8.5, leading=11.5, textColor=TINTA_SUAVE)
E_ROTULO = _estilo("rotulo", fontSize=8, leading=10, textColor=TINTA_SUAVE)
E_NUMERO = _estilo("numero", fontSize=12.5, leading=15)
E_NOME = _estilo("nome", fontName="Helvetica-Bold", fontSize=10, leading=13)
E_VALOR = _estilo("valor", fontName="Helvetica-Bold", fontSize=10, leading=13, alignment=TA_RIGHT)
E_TABELA = _estilo("tabela", fontSize=7.5, leading=9.5)
E_TABELA_DIR = _estilo("tabela_dir", fontSize=7.5, leading=9.5, alignment=TA_RIGHT)
E_TABELA_CAB = _estilo("tabela_cab", fontName="Helvetica-Bold", fontSize=7.5, leading=9.5, textColor=colors.white)


# ---------------------------------------------------------------------------
# Peças visuais
# ---------------------------------------------------------------------------
def _faixa_resumo(resumo: dict[str, str]) -> Table:
    """Valor, período, dias e IR lado a lado, com o fio superior do site."""
    itens = [
        ("Valor aplicado", resumo["valor_inicial"]),
        ("Período", f"{resumo['data_inicio']} a {resumo['data_fim']}"),
        ("Dias corridos", resumo["dc"]),
        ("Dias úteis", resumo["du"]),
        ("Alíquota IR", resumo["aliquota"]),
    ]
    celulas = [
        [Paragraph(_paragrafo(rotulo), E_ROTULO), Paragraph(_paragrafo(valor), E_NUMERO)]
        for rotulo, valor in itens
    ]
    larguras = [0.20, 0.38, 0.14, 0.12, 0.16]
    tabela = Table([celulas], colWidths=[LARGURA_UTIL * f for f in larguras], hAlign="LEFT")
    tabela.setStyle(
        TableStyle(
            [
                ("LINEABOVE", (0, 0), (-1, 0), 1.6, TINTA),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return tabela


def _barra(proporcao: float, cor: str, largura: float, altura: float = 6) -> Drawing:
    d = Drawing(largura, altura)
    d.add(Rect(0, 0, largura, altura, fillColor=NEVOA, strokeColor=None))
    d.add(Rect(0, 0, largura * min(max(proporcao, 0.0), 1.0), altura, fillColor=colors.HexColor(cor), strokeColor=None))
    return d


def _placar(
    produtos: Sequence[dict[str, Any]],
    resumo: dict[str, str],
    bloqueados: Sequence[dict[str, Any]] = (),
) -> list:
    melhor = produtos[0]
    maior = melhor["rendimento_liquido"]
    elementos: list = [
        Paragraph(
            _paragrafo(
                f"Aplicando {resumo['valor_inicial']} de {resumo['data_inicio']} a {resumo['data_fim']}, "
                "a melhor opção é"
            ),
            E_SUAVE,
        ),
        Spacer(1, 2),
        Paragraph(
            _paragrafo(melhor["nome"]),
            _estilo("vencedor", fontName="Helvetica-Bold", fontSize=24, leading=28, textColor=colors.HexColor(melhor["cor"])),
        ),
        Paragraph(
            f"<b>{_paragrafo(melhor['valor_liquido_fmt'])}</b> "
            f"<font color='#5B6475' size='9'>no resgate, já descontados "
            f"{_paragrafo(resumo.get('descontos', 'IR e custódia'))}</font>",
            _estilo("valor_vencedor", fontSize=13, leading=17),
        ),
        Spacer(1, 4),
    ]

    largura_nome = LARGURA_UTIL - 10 * mm
    linhas = []
    estilos_tabela = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 1),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
    ]
    for i, p in enumerate(produtos):
        proporcao = p["rendimento_liquido"] / maior if maior > 0 else 0.0
        comparacao = "melhor opção" if i == 0 else f"{p['diferenca_fmt']} a menos"
        interno = Table(
            [
                [Paragraph(_paragrafo(p["nome"]), E_NOME), Paragraph(_paragrafo(p["valor_liquido_fmt"]), E_VALOR)],
                [_barra(proporcao, p["cor"], largura_nome), ""],
                [Paragraph(f"<b>{_paragrafo(comparacao)}</b>, {_paragrafo(p['detalhe'])}", E_SUAVE), ""],
            ],
            colWidths=[largura_nome * 0.68, largura_nome * 0.32],
            rowHeights=[None, 9, None],
            hAlign="LEFT",
        )
        interno.setStyle(
            TableStyle(estilos_tabela + [("SPAN", (0, 1), (1, 1)), ("SPAN", (0, 2), (1, 2))])
        )
        linhas.append([Paragraph(f"{i + 1}º", _estilo("pos", fontName="Helvetica-Bold", textColor=TINTA_SUAVE)), interno])

    # Produtos abaixo da carência: sem posição e sem valor, só o aviso.
    for b in bloqueados:
        titulo, _, resto = str(b["aviso"]).partition(":")
        interno = Table(
            [
                [
                    Paragraph(
                        f"{_paragrafo(b['nome'])} <font color='#5B6475' size='8.5'>{_paragrafo(b.get('taxa', ''))}</font>",
                        E_NOME,
                    ),
                    Paragraph("<font color='#5B6475'>sem valor</font>", E_VALOR),
                ],
                [Paragraph(f"<font color='#A23B2A'><b>{_paragrafo(titulo)}:</b></font>{_paragrafo(resto)}", E_SUAVE), ""],
            ],
            colWidths=[largura_nome * 0.68, largura_nome * 0.32],
            hAlign="LEFT",
        )
        interno.setStyle(TableStyle(estilos_tabela + [("SPAN", (0, 1), (1, 1))]))
        linhas.append([Paragraph("–", _estilo("pos_b", fontName="Helvetica-Bold", textColor=TINTA_SUAVE)), interno])

    ranking = Table(linhas, colWidths=[10 * mm, largura_nome], hAlign="LEFT")
    ranking.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LINEABOVE", (0, 0), (-1, -1), 0.6, LINHA),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    elementos.append(ranking)
    return elementos


def _por_que(frases: Sequence[str]) -> Table:
    conteudo = [Paragraph("<b>Por que este resultado?</b>", E_TEXTO)]
    conteudo += [Paragraph(_paragrafo(f), E_TEXTO) for f in frases]
    caixa = Table([[c] for c in conteudo], colWidths=[LARGURA_UTIL - 4 * mm], hAlign="LEFT")
    caixa.setStyle(
        TableStyle(
            [
                ("LINEBEFORE", (0, 0), (0, -1), 2.2, TINTA),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 1.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
            ]
        )
    )
    return caixa


def _regua_ir(faixas: Sequence[tuple[int, int, str, str]], dias: int) -> Drawing:
    """faixas = (inicio, fim, 'alíquota formatada', 'texto da faixa'); a última é aberta."""
    altura = 26
    d = Drawing(LARGURA_UTIL, altura + 8)
    largura = LARGURA_UTIL / len(faixas)
    marcador_x = None
    for i, (inicio, fim, aliquota, texto) in enumerate(faixas):
        x = i * largura
        ultimo = i == len(faixas) - 1
        fim_visual = inicio + 360 if ultimo else fim
        atual = inicio <= dias <= (fim if not ultimo else 10**9)
        if atual:
            fracao = min(max((dias - inicio) / max(fim_visual - inicio, 1), 0.0), 1.0)
            marcador_x = x + fracao * (largura - 2)
        d.add(Rect(x, 4, largura - 2, altura, fillColor=TINTA if atual else NEVOA, strokeColor=None))
        d.add(String(x + 6, 19, _sanitiza(aliquota), fontName="Helvetica-Bold", fontSize=9.5,
                     fillColor=colors.white if atual else TINTA_SUAVE))
        d.add(String(x + 6, 8.5, _sanitiza(texto), fontName="Helvetica", fontSize=7.5,
                     fillColor=colors.HexColor("#DCE3EC") if atual else TINTA_SUAVE))
    if marcador_x is not None:
        d.add(Rect(marcador_x - 1.2, 0, 2.4, altura + 8, fillColor=MARCADOR, strokeColor=None))
    return d


def _grafico_destino(produtos: Sequence[dict[str, Any]]) -> Drawing:
    """Barras empilhadas: rendimento bruto dividido em líquido, IOF, IR e custódia."""
    largura_rotulo = 34 * mm
    largura_barras = LARGURA_UTIL - largura_rotulo - 4
    altura_barra, espaco = 14, 9
    altura = len(produtos) * (altura_barra + espaco) + 30
    d = Drawing(LARGURA_UTIL, altura)
    maior_bruto = max((p["rendimento_liquido"] + p.get("iof", 0.0) + p["ir"] + p["custodia"]) for p in produtos) or 1.0
    escala = largura_barras / maior_bruto
    tem_iof = any(p.get("iof", 0.0) > 0 for p in produtos)

    # Legenda
    legenda = [("Fica com você (cor do produto)", None)]
    if tem_iof:
        legenda.append(("IOF", COR_IOF))
    legenda += [("Imposto de renda", COR_IR), ("Custódia do Tesouro", COR_CUSTODIA)]
    x_leg = largura_rotulo
    for rotulo, cor in legenda:
        if cor is not None:
            d.add(Rect(x_leg, altura - 9, 8, 8, fillColor=cor, strokeColor=None))
            d.add(String(x_leg + 11, altura - 8, rotulo, fontName="Helvetica", fontSize=8, fillColor=TINTA_SUAVE))
            x_leg += 40 if rotulo == "IOF" else 110
        else:
            d.add(String(x_leg, altura - 8, rotulo, fontName="Helvetica", fontSize=8, fillColor=TINTA_SUAVE))
            x_leg += 135

    y = altura - 24 - altura_barra
    for p in produtos:
        d.add(String(largura_rotulo - 6, y + 4, _sanitiza(p["nome"])[:28], fontName="Helvetica", fontSize=8.5,
                     fillColor=TINTA, textAnchor="end"))
        x = largura_rotulo
        partes = (
            (p["rendimento_liquido"], colors.HexColor(p["cor"])),
            (p.get("iof", 0.0), COR_IOF),
            (p["ir"], COR_IR),
            (p["custodia"], COR_CUSTODIA),
        )
        for valor, cor in partes:
            w = max(valor, 0.0) * escala
            if w > 0:
                d.add(Rect(x, y, w, altura_barra, fillColor=cor, strokeColor=None))
                x += w
        texto = _sanitiza(p.get("rendimento_liquido_fmt", ""))
        if p["rendimento_liquido"] * escala > 70:
            d.add(String(largura_rotulo + 5, y + 4, texto, fontName="Helvetica-Bold", fontSize=8, fillColor=colors.white))
        y -= altura_barra + espaco
    d.add(Line(largura_rotulo, 2, largura_rotulo, altura - 18, strokeColor=LINHA, strokeWidth=0.6))
    return d


def _tabela_completa(tabela_exibicao: pd.DataFrame) -> Table:
    colunas = [
        ("Produto", "Produto"),
        ("Taxa Bruta a.a.", "Taxa bruta a.a."),
        ("Rendimento Bruto", "Rendimento bruto"),
        ("IOF", "IOF"),
        ("IR", "IR"),
        ("Custódia B3", "Custódia"),
        ("Valor Líquido", "Valor líquido"),
        ("Taxa Líquida a.a.", "Taxa líquida a.a."),
    ]
    colunas = [(c, t) for c, t in colunas if c in tabela_exibicao.columns]
    e_cab_dir = ParagraphStyle("tabela_cab_dir", parent=E_TABELA_CAB, alignment=TA_RIGHT)
    dados = [[Paragraph(_paragrafo(t), E_TABELA_CAB if i == 0 else e_cab_dir) for i, (_, t) in enumerate(colunas)]]
    for _, linha in tabela_exibicao.iterrows():
        dados.append(
            [Paragraph(_paragrafo(linha[c]), E_TABELA if i == 0 else E_TABELA_DIR) for i, (c, _) in enumerate(colunas)]
        )
    # Com a coluna do IOF (oito colunas), o nome do produto cede espaço para os valores
    # em reais não quebrarem em duas linhas.
    if len(colunas) <= 7:
        larguras = [0.24] + [0.76 / (len(colunas) - 1)] * (len(colunas) - 1)
    else:
        pesos = {"Produto": 1.4, "Valor Líquido": 1.3}
        total = sum(pesos.get(c, 1.0) for c, _ in colunas)
        larguras = [pesos.get(c, 1.0) / total for c, _ in colunas]
    tabela = Table(dados, colWidths=[LARGURA_UTIL * f for f in larguras], repeatRows=1, hAlign="LEFT")
    tabela.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), TINTA),
                ("LINEBELOW", (0, 1), (-1, -1), 0.5, LINHA),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return tabela


def _faz_rodape(creditos: dict[str, Any] | None):
    """Rodapé de cada página: aviso curto, página e (se houver) os créditos com o link."""

    def _rodape(canvas, doc) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(TINTA_SUAVE)
        canvas.drawString(
            MARGEM + 6, 9 * mm,
            "Simulação gerada pela Bússola da Renda Fixa. Não é recomendação de investimento.",
        )
        canvas.drawRightString(LARGURA_PAGINA - MARGEM - 6, 9 * mm, f"Página {doc.page}")
        if creditos and creditos.get("direitos"):
            texto = _sanitiza(creditos["direitos"])
            canvas.drawString(MARGEM + 6, 5.5 * mm, texto)
            url = str(creditos.get("linkedin") or "")
            if url.startswith("https://"):
                rotulo = _sanitiza(creditos.get("linkedin_rotulo") or "LinkedIn")
                x = LARGURA_PAGINA - MARGEM - 6 - canvas.stringWidth(rotulo, "Helvetica", 7.5)
                canvas.setFillColor(TINTA)
                canvas.drawString(x, 5.5 * mm, rotulo)
                canvas.linkURL(url, (x, 4.5 * mm, LARGURA_PAGINA - MARGEM - 6, 8 * mm), relative=0)
        canvas.restoreState()

    return _rodape


def _bloco_fontes(creditos: dict[str, Any]) -> list:
    """Seção final: de onde vêm os dados, aviso legal e marca."""
    itens: list = [Spacer(1, 10), Paragraph("Fontes dos dados e avisos", E_SECAO), Spacer(1, 3)]
    for titulo, descricao in creditos.get("fontes", []):
        itens.append(Paragraph(f"<b>{_paragrafo(titulo)}:</b> {_paragrafo(descricao)}", E_SUAVE))
    if creditos.get("aviso"):
        itens += [Spacer(1, 4), Paragraph(f"<b>Aviso:</b> {_paragrafo(creditos['aviso'])}", E_SUAVE)]
    if creditos.get("marca"):
        itens += [Spacer(1, 2), Paragraph(_paragrafo(creditos["marca"]), E_SUAVE)]
    return [KeepTogether(itens)]


# ---------------------------------------------------------------------------
# Função pública
# ---------------------------------------------------------------------------
def gerar_pdf_comparativo(
    tabela_exibicao: pd.DataFrame,
    resumo: dict[str, str],
    produtos: Sequence[dict[str, Any]] | None = None,
    explicacao: Sequence[str] | None = None,
    faixas_ir: Sequence[tuple[int, int, str, str]] | None = None,
    texto_ir: str | None = None,
    creditos: dict[str, Any] | None = None,
    bloqueados: Sequence[dict[str, Any]] | None = None,
) -> bytes:
    """Monta o PDF.

    `produtos` vem ordenado do melhor para o pior, cada um com: nome, cor (hex),
    valor_liquido_fmt, diferenca_fmt, detalhe, rendimento_liquido, rendimento_liquido_fmt,
    ir, custodia e, opcional, iof.
    `resumo` pode trazer "descontos" (ex.: "IOF, IR e custódia") para a frase do placar.
    Sem `produtos`, o PDF sai só com o resumo e a tabela (formato antigo, compatível).
    `bloqueados` (opcional): produtos abaixo da carência, cada um com nome, taxa e aviso
    ("Sem liquidez neste prazo: ..."); entram no fim do placar sem valor.
    `creditos` (opcional): direitos, linkedin, linkedin_rotulo, fontes [(titulo, descricao)], aviso, marca.
    """
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4, title="Bússola da Renda Fixa: comparativo",
        leftMargin=MARGEM, rightMargin=MARGEM, topMargin=14 * mm, bottomMargin=16 * mm,
    )

    elementos: list = [
        Paragraph("Bússola da Renda Fixa", E_TITULO),
        Paragraph(
            _paragrafo(
                f"Compare LCI, CDB e Tesouro Direto depois do IR. Quanto sobra no bolso em cada aplicação, já descontados IR e custódia. "
                f"Gerado em {date.today():%d/%m/%Y}."
            ),
            E_SUBTITULO,
        ),
        Spacer(1, 8),
        _faixa_resumo(resumo),
        Spacer(1, 8),
    ]

    if produtos:
        elementos += [Paragraph("Resultado", E_SECAO), Spacer(1, 4)]
        elementos += _placar(produtos, resumo, bloqueados or ())
        elementos.append(Spacer(1, 6))
        if explicacao:
            elementos += [_por_que(explicacao), Spacer(1, 8)]
        if faixas_ir:
            elementos.append(
                KeepTogether(
                    [
                        Paragraph("Imposto de renda pelo prazo", E_SECAO),
                        Spacer(1, 4),
                        _regua_ir(faixas_ir, int(resumo["dc"])),
                        Spacer(1, 4),
                        Paragraph(_paragrafo(texto_ir or ""), E_SUAVE),
                        Spacer(1, 8),
                    ]
                )
            )
        elementos.append(
            KeepTogether(
                [
                    Paragraph("Para onde vai o rendimento", E_SECAO),
                    Paragraph("A barra inteira é o rendimento bruto. A parte colorida é o que sobra para você.", E_SUAVE),
                    Spacer(1, 6),
                    _grafico_destino(produtos),
                    Spacer(1, 8),
                ]
            )
        )
    else:
        elementos += [Paragraph(_paragrafo(resumo["melhor"]), E_TEXTO), Spacer(1, 12)]

    elementos += [Paragraph("Tabela completa", E_SECAO), _tabela_completa(tabela_exibicao)]

    if creditos:
        elementos += _bloco_fontes(creditos)

    rodape = _faz_rodape(creditos)
    doc.build(elementos, onFirstPage=rodape, onLaterPages=rodape)
    return buffer.getvalue()
