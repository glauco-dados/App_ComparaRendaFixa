from __future__ import annotations

import base64
import html
import json
import re
import zlib
from datetime import date, timedelta
from typing import Any

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core.calculos import (
    DIAS_ISENCAO_IOF,
    IR_REGRESSIVO,
    aliquota_iof,
    aliquota_ir,
    calcula_produto,
    percentual_sobre_indice,
    spread_sobre_indice,
    taxa_bruta_por_taxa_liquida,
    taxa_composta,
)
from core.produtos import (
    TIPOS_ISENTOS,
    abaixo_da_carencia,
    carencia_meses,
    data_minima_resgate,
    eh_isento,
)
from core.calendario import (
    CALENDARIO_PADRAO,
    dias_corridos,
    dias_uteis_bizdays,
)
from core.copom import (
    Trajetoria,
    aplica_percentual,
    aplica_spread,
    calendario_copom_no_periodo,
    constroi_trajetoria,
    constroi_trajetoria_cdi,
    taxa_efetiva_da_trajetoria,
)
from core.formato import (
    decimal_to_pct,
    formata_moeda,
    formata_pct,
    parse_moeda_brl,
    pct_to_decimal,
)
from core.serie import serie_temporal_valor_liquido
from data.bcb import VAR_OFFLINE, busca_cdi_aa, busca_selic_meta_aa, diagnostico, modo_offline
from report.pdf import gerar_pdf_comparativo

st.set_page_config(page_title="Bússola da Renda Fixa", layout="wide")

TAXA_CUSTODIA_TESOURO_AA_PADRAO = 0.002  # 0,20% a.a.

COR_TIPO_PRODUTO = {
    "LCI": "#0B8A4E",
    "LCA": "#5F8A1E",
    "LIG": "#0F7C86",
    "LCD": "#A8326E",
    "CDB": "#005CA9",
    "TESOURO": "#6D3FD6",
}
TIPOS_PRODUTO = ["LCI", "LCA", "LIG", "LCD", "CDB", "TESOURO"]

# Tons para quando há mais de um produto do mesmo tipo (ex.: duas ofertas de CDB):
# o gráfico e o placar continuam dizendo "isto é um CDB" pela família de cor.
TONS_TIPO_PRODUTO = {
    "LCI": ["#0B8A4E", "#5DB98A", "#08623A"],
    "LCA": ["#5F8A1E", "#97BC5A", "#43620F"],
    "LIG": ["#0F7C86", "#5DB2BA", "#0A565D"],
    "LCD": ["#A8326E", "#D27AA6", "#76204C"],
    "CDB": ["#005CA9", "#5B9BD5", "#003F75"],
    "TESOURO": ["#6D3FD6", "#A88BEA", "#4B2A9A"],
}

# =========================================================
# Identidade visual
#
# Só aparência: nada aqui participa de cálculo. As classes .st-key-* são geradas pelo
# Streamlit a partir do parâmetro key= dos containers, o que deixa o CSS preso a blocos
# específicos do app e não ao HTML interno do Streamlit, que muda entre versões.
# =========================================================
ESTILO_GLOBAL = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,500;12..96,700&family=Instrument+Sans:wght@400;500;600&display=swap');

:root {
  --tinta: #17233B;
  --tinta-suave: #5B6475;
  --nevoa: #EEF3F7;
  --linha: #D9E1EA;
  --cdb: #005CA9;
}

html, body, .stApp, .stApp :is(p, li, label, input, textarea, button, select, h4, h5, h6, td, th),
.stApp :is(span, div):not([data-testid="stIconMaterial"]) {
  font-family: 'Instrument Sans', system-ui, sans-serif;
}
/* Os ícones do Streamlit são uma fonte: precisam manter a família própria. */
[data-testid="stIconMaterial"], .material-symbols-rounded {
  font-family: 'Material Symbols Rounded' !important;
}
.stApp { color: var(--tinta); }
[data-testid="stMetricValue"], .placar, [data-testid="stDataFrame"] {
  font-variant-numeric: tabular-nums;
}

/* Cabeçalho */
h1, h2, h3, .placar-vencedor, .placar-valor {
  font-family: 'Bricolage Grotesque', 'Instrument Sans', sans-serif !important;
  letter-spacing: -0.01em;
}
h1 { font-size: clamp(1.9rem, 1.2rem + 2.6vw, 2.9rem) !important; line-height: 1.08 !important; }
h2, h3 { font-weight: 700 !important; }
[data-testid="stMainBlockContainer"] { padding-top: 2.5rem; max-width: 64rem; }

/* Faixa com prazo e IR: compacta e sempre lado a lado, inclusive no celular */
.st-key-resumo [data-testid="stHorizontalBlock"] { flex-wrap: nowrap; gap: 0.75rem; }
.st-key-resumo [data-testid="stColumn"] { min-width: 0; }
.st-key-resumo [data-testid="stMetric"] {
  border-top: 2px solid var(--tinta); padding-top: 0.35rem;
}
.st-key-resumo [data-testid="stMetricValue"] { font-size: 1.6rem; }
.st-key-resumo [data-testid="stMetricLabel"] p { color: var(--tinta-suave); }

@media (max-width: 640px) {
  [data-testid="stMainBlockContainer"] { padding: 1.25rem 1rem 6rem; }
  .st-key-resumo [data-testid="stMetricValue"] { font-size: 1.25rem; }
}

/* Perguntas principais: o único bloco com fundo, porque é onde a pessoa age */
.st-key-perguntas { background: var(--nevoa); border-color: var(--nevoa) !important; }
.st-key-perguntas [data-testid="stButtonGroup"] > div { flex-wrap: wrap; row-gap: 0.35rem; }
.st-key-perguntas label p { font-weight: 600; color: var(--tinta); font-size: 1rem; }

/* Régua do IR regressivo */
.regua { margin: 0.4rem 0 0.25rem; }
.regua-faixas { position: relative; display: grid; grid-template-columns: repeat(4, 1fr); gap: 3px; }
.regua-faixa {
  background: var(--nevoa); padding: 0.35rem 0.5rem; display: flex; flex-direction: column;
  font-size: 0.8rem; color: var(--tinta-suave); line-height: 1.25;
}
.regua-faixa b { font-size: 0.95rem; color: var(--tinta-suave); }
.regua-faixa.atual { background: var(--tinta); color: #DCE3EC; }
.regua-faixa.atual b { color: #FFFFFF; }
.regua-marcador {
  position: absolute; top: -5px; bottom: -5px; width: 3px; margin-left: -1px;
  background: #F2B33D; border-radius: 2px;
}
.regua p.regua-texto { font-size: 0.9rem; color: var(--tinta-suave); margin: 0.5rem 0 0; }
.regua p.regua-texto b { color: var(--tinta); font-weight: 600; }

/* Por que este resultado */
.porque { border-left: 3px solid var(--tinta); padding: 0.1rem 0 0.1rem 0.9rem; margin: 0.25rem 0 0.75rem; }
.porque p { margin: 0 0 0.35rem; max-width: 68ch; }
.porque p.porque-titulo { font-weight: 600; margin-bottom: 0.2rem; }

/* Rodapé: créditos, fontes e avisos */
.rodape { border-top: 1px solid var(--linha, #D9E1EA); margin-top: 2.5rem; padding-top: 1.1rem; font-size: 0.85rem; color: var(--tinta-suave); }
.rodape p { margin: 0 0 0.6rem; max-width: 80ch; line-height: 1.5; }
.rodape b { color: var(--tinta); font-weight: 600; }
.rodape a { color: var(--tinta); text-decoration: underline; text-underline-offset: 2px; }
.rodape a:focus-visible { outline: 3px solid #F2B33D; outline-offset: 2px; }
.rodape .creditos { color: var(--tinta); font-size: 0.9rem; margin-top: 0.9rem; }

/* Lista curta dos produtos comparados */
ul.lista-produtos { list-style: none; padding: 0 !important; margin: 0 0 0.25rem !important; display: flex; flex-wrap: wrap; gap: 0.35rem 1.25rem; }
ul.lista-produtos li { margin: 0 !important; display: flex; align-items: center; gap: 0.4rem; }
ul.lista-produtos li i { width: 0.7rem; height: 0.7rem; border-radius: 2px; display: inline-block; }

/* Placar: o resultado principal */
.placar { margin: 0.25rem 0 0.5rem; }
.placar p { margin: 0; }
.placar-veredito { color: var(--tinta-suave); margin: 0 0 0.15rem; font-size: 0.95rem; }
.placar p.placar-vencedor {
  font-size: clamp(1.7rem, 1.1rem + 2.4vw, 2.6rem); font-weight: 700;
  line-height: 1.05; margin: 0;
}
.placar p.placar-valor { font-size: 1.35rem; font-weight: 500; line-height: 1.3; margin: 0.25rem 0 1.25rem; }
.placar-valor span { font-family: 'Instrument Sans', sans-serif; font-size: 0.95rem; color: var(--tinta-suave); }
.placar ol { list-style: none; padding: 0 !important; margin: 0 !important; counter-reset: pos; }
.placar li {
  counter-increment: pos; display: grid; gap: 0.15rem 0.9rem;
  grid-template-columns: 1.6rem minmax(0, 1fr) auto;
  padding: 0.7rem 0; margin: 0 !important; border-top: 1px solid var(--linha);
}
.placar li::before {
  content: counter(pos) "º"; grid-row: 1 / span 3; color: var(--tinta-suave);
  font-weight: 600; padding-top: 0.05rem;
}
.placar-nome { font-weight: 600; overflow-wrap: anywhere; }
.placar-taxa {
  display: block; font-weight: 500; font-size: 0.85rem; color: var(--tinta-suave);
}
.placar .placar-taxa-vencedor { color: var(--tinta-suave); font-size: 0.95rem; margin: -0.1rem 0 0.2rem; }
.placar-liquido { font-weight: 600; text-align: right; white-space: nowrap; }
.placar-barra { grid-column: 2 / span 2; height: 0.55rem; background: var(--nevoa); border-radius: 2px; }
.placar-barra i { display: block; height: 100%; border-radius: 2px; }
.placar-detalhe { grid-column: 2 / span 2; font-size: 0.85rem; line-height: 1.45; color: var(--tinta-suave); }
.placar-diferenca { font-weight: 600; color: var(--tinta); }
/* Produto abaixo da carência: fica no fim da lista, sem posição e sem valor */
.placar li.placar-bloqueado { counter-increment: none; }
.placar li.placar-bloqueado::before { content: "–"; }
.placar-bloqueado .placar-liquido { color: var(--tinta-suave); font-weight: 500; }
.placar-aviso { grid-column: 2 / span 2; font-size: 0.85rem; line-height: 1.45; color: var(--tinta); }
.placar-aviso b { color: #A23B2A; }

/* Cartões de produto: a cor da borda diz o tipo */
[class*="st-key-produto_"] { border-left-width: 5px !important; }
</style>
"""


def html_moeda(valor: float) -> str:
    """Moeda para HTML: o '$' vira entidade, senão o Markdown do Streamlit lê
    'R$ 1 ... R$ 2' como fórmula LaTeX e some com os valores."""
    return html.escape(formata_moeda(valor)).replace("$", "&#36;")


def md_moeda(valor: float) -> str:
    """Moeda para texto Markdown (st.caption, st.markdown) sem virar LaTeX."""
    return formata_moeda(valor).replace("$", "\\$")


def cores_por_rotulo(cards: list[dict[str, Any]]) -> dict[str, str]:
    """Uma cor por produto, na família de cor do tipo (verde LCI, azul CDB, roxo Tesouro etc.)."""
    usados: dict[str, int] = {}
    cores = {}
    for card in cards:
        tons = TONS_TIPO_PRODUTO.get(card["tipo"], TONS_TIPO_PRODUTO["CDB"])
        n = usados.get(card["tipo"], 0)
        cores[card["rotulo"]] = tons[n % len(tons)]
        usados[card["tipo"]] = n + 1
    return cores

MESES_PT_ABREV = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"]


# =========================================================
# Envelopes de cache
#
# O cache é aplicado aqui, na raiz de composição, e não dentro de core/ — assim os
# módulos de domínio permanecem puros e testáveis fora do runtime do Streamlit.
#
# O Streamlit reexecuta este arquivo inteiro a cada tecla digitada em qualquer widget.
# Sem estes envelopes, cada dígito no valor inicial refazia a projeção diária de todos os
# produtos E montava um documento ReportLab completo, mesmo que ninguém fosse baixá-lo.
#
# Regra que precisa continuar valendo: as funções envelopadas não podem ler
# st.session_state nem fazer chamada de rede por dentro — essas dependências não entram
# na chave do cache e serviriam dados velhos em silêncio.
# =========================================================
AssinaturaProduto = tuple[str, str, str | None, float, tuple[tuple[date, ...], tuple[float, ...]] | None]


def assinatura_produtos(cards: list[dict[str, Any]]) -> tuple[AssinaturaProduto, ...]:
    """Chave de cache explícita e hashável para a lista de produtos."""
    return tuple(
        (
            card["rotulo"],
            card["tipo"],
            card.get("subtipo"),
            float(card["taxa_aa"]),
            (card["trajetoria"].datas, card["trajetoria"].niveis) if card.get("trajetoria") else None,
        )
        for card in cards
    )


@st.cache_data(show_spinner=False, max_entries=128, ttl=3600)
def serie_temporal_cache(
    valor_inicial: float,
    assinatura: tuple[AssinaturaProduto, ...],
    data_inicio: date,
    data_fim: date,
    calendario_nome: str,
    taxa_custodia_aa: float,
    aplicar_isencao_selic_10k: bool,
) -> pd.DataFrame:
    produtos = [
        {
            "rotulo": rotulo,
            "tipo": tipo,
            "subtipo": subtipo,
            "taxa_aa": taxa_aa,
            "trajetoria": Trajetoria(datas=traj[0], niveis=traj[1]) if traj else None,
        }
        for rotulo, tipo, subtipo, taxa_aa, traj in assinatura
    ]
    return serie_temporal_valor_liquido(
        valor_inicial=valor_inicial,
        produtos_calc=produtos,
        data_inicio=data_inicio,
        data_fim=data_fim,
        calendario_nome=calendario_nome,
        taxa_custodia_aa=taxa_custodia_aa,
        aplicar_isencao_selic_10k=aplicar_isencao_selic_10k,
    )


@st.cache_data(show_spinner=False, max_entries=128, ttl=3600)
def pdf_cache(
    tabela_exibicao: pd.DataFrame,
    resumo: dict[str, str],
    produtos: tuple = (),
    explicacao: tuple = (),
    faixas_ir: tuple = (),
    texto_ir: str = "",
    creditos: dict | None = None,
    bloqueados: tuple = (),
) -> bytes:
    return gerar_pdf_comparativo(
        tabela_exibicao, resumo,
        produtos=[dict(p) for p in produtos], explicacao=list(explicacao),
        faixas_ir=list(faixas_ir), texto_ir=texto_ir, creditos=creditos,
        bloqueados=[dict(b) for b in bloqueados],
    )


def html_para_texto(trecho: str) -> str:
    """Tira a marcação HTML das frases do site para reaproveitá-las no PDF."""
    return html.unescape(re.sub(r"<[^>]+>", "", trecho))


# =========================================================
# Helpers de UI
# =========================================================
def rotulo_automatico(tipo: str, indexador_ou_subtipo: str) -> str:
    if tipo == "TESOURO":
        return indexador_ou_subtipo
    return f"{tipo} ({indexador_ou_subtipo})"


def _subtipo_key_padrao(key_prefix: str, tipo: str) -> str:
    return f"{key_prefix}_subtipo_tesouro" if tipo == "TESOURO" else f"{key_prefix}_subtipo_lci_cdb"


def _subtipo_default(tipo: str) -> str:
    return "Tesouro Prefixado" if tipo == "TESOURO" else "CDI"


def _atualiza_rotulo_automatico(key_prefix: str) -> None:
    tipo = st.session_state[f"{key_prefix}_tipo"]
    subtipo_key = _subtipo_key_padrao(key_prefix, tipo)
    subtipo = st.session_state.get(subtipo_key, _subtipo_default(tipo))
    st.session_state[f"{key_prefix}_rotulo"] = rotulo_automatico(tipo, subtipo)


def rotulos_unicos(rotulos: list[str]) -> list[str]:
    """Desambigua rótulos repetidos (ex.: duas ofertas de CDB) anexando '(2)', '(3)' etc."""
    contagem: dict[str, int] = {}
    resultado = []
    for r in rotulos:
        contagem[r] = contagem.get(r, 0) + 1
        resultado.append(r if contagem[r] == 1 else f"{r} ({contagem[r]})")
    return resultado


def gera_ticks_meses_pt(data_inicio: date, data_fim: date) -> tuple[list[pd.Timestamp], list[str]]:
    """Gera as posições e os rótulos (em português) das marcações mensais do eixo X."""
    inicio_mes = pd.Timestamp(data_inicio).replace(day=1)
    ticks = pd.date_range(inicio_mes, data_fim, freq="MS")
    ticktext = [f"{MESES_PT_ABREV[d.month - 1]}/{d.year}" for d in ticks]
    return list(ticks), ticktext


# =========================================================
# Entradas de taxa por indexador (widgets)
# =========================================================
def numero(coluna, rotulo: str, *, key: str, padrao: float, **kwargs) -> float:
    """number_input que só passa o valor padrão quando a chave ainda não existe.

    Quando uma simulação é aberta por link, os valores entram direto no session_state;
    passar value= de novo faria o Streamlit exibir um aviso amarelo de conflito.
    """
    if key not in st.session_state:
        kwargs["value"] = padrao
    return coluna.number_input(rotulo, key=key, **kwargs)


def input_taxa_bruta_lci_cdb(
    coluna,
    produto: str,
    indexador: str,
    key_prefix: str,
    default_pre: float,
    default_pct_cdi: float,
    default_ipca_pre: float,
) -> float:
    if indexador == "CDI":
        cdi_aa = busca_cdi_aa()
        if cdi_aa is None:
            coluna.caption("CDI não obtido do Banco Central; informe manualmente.")
            cdi_aa = pct_to_decimal(
                numero(
                    coluna,
                    f"{produto}: CDI ao ano (%)",
                    padrao=13.90,
                    step=0.05,
                    format="%.2f",
                    key=f"{key_prefix}_cdi_manual",
                )
            )
        else:
            coluna.caption(f"CDI vigente (Banco Central): {formata_pct(cdi_aa)} a.a.")
        percentual_cdi = numero(
            coluna,
            f"{produto}: quanto paga do CDI (%)",
            padrao=default_pct_cdi,
            step=1.00,
            format="%.2f",
            key=f"{key_prefix}_pct_cdi",
        )
        return cdi_aa * pct_to_decimal(percentual_cdi)

    if indexador == "IPCA+":
        prefixada = numero(
            coluna,
            f"{produto}: taxa fixa acima da inflação (%)",
            padrao=default_ipca_pre,
            step=0.10,
            format="%.2f",
            key=f"{key_prefix}_ipca_pre",
        )
        ipca_estimado = numero(
            coluna,
            f"{produto}: inflação (IPCA) esperada por ano (%)",
            padrao=4.50,
            step=0.10,
            format="%.2f",
            key=f"{key_prefix}_ipca_est",
        )
        return taxa_composta(pct_to_decimal(prefixada), pct_to_decimal(ipca_estimado))

    taxa = numero(
        coluna,
        f"{produto}: taxa ao ano, antes do IR (%)",
        padrao=default_pre,
        step=0.10,
        format="%.2f",
        key=f"{key_prefix}_pre",
    )
    return pct_to_decimal(taxa)


def input_taxa_bruta_tesouro(coluna, produto_tesouro: str, key_prefix: str) -> float:
    if produto_tesouro == "Tesouro Selic":
        selic_aa = busca_selic_meta_aa()
        if selic_aa is None:
            coluna.caption("Selic não obtida do Banco Central; valor padrão sugerido.")
            selic_default_pct = 14.00
        else:
            coluna.caption(f"Meta Selic vigente (Banco Central): {formata_pct(selic_aa)} a.a.")
            selic_default_pct = round(decimal_to_pct(selic_aa), 4)
        selic_informada = numero(
            coluna,
            "Tesouro Selic: taxa Selic (%)",
            padrao=selic_default_pct,
            step=0.05,
            format="%.2f",
            key=f"{key_prefix}_tesouro_selic_taxa",
        )
        spread = numero(
            coluna,
            "Tesouro Selic: taxa extra sobre a Selic (%)",
            padrao=0.0739,
            step=0.0001,
            format="%.4f",
            key=f"{key_prefix}_tesouro_selic_spread",
        )
        return taxa_composta(pct_to_decimal(selic_informada), pct_to_decimal(spread))

    if produto_tesouro == "Tesouro IPCA+":
        prefixada = numero(
            coluna,
            "Tesouro IPCA+: taxa fixa acima da inflação (%)",
            padrao=6.00,
            step=0.10,
            format="%.2f",
            key=f"{key_prefix}_tesouro_ipca_pre",
        )
        ipca_estimado = numero(
            coluna,
            "Tesouro IPCA+: inflação (IPCA) esperada por ano (%)",
            padrao=4.50,
            step=0.10,
            format="%.2f",
            key=f"{key_prefix}_tesouro_ipca_est",
        )
        return taxa_composta(pct_to_decimal(prefixada), pct_to_decimal(ipca_estimado))

    taxa = numero(
        coluna,
        "Tesouro Prefixado: taxa ao ano, antes do IR (%)",
        padrao=14.00,
        step=0.10,
        format="%.2f",
        key=f"{key_prefix}_tesouro_pre",
    )
    return pct_to_decimal(taxa)


# =========================================================
# Simulação compartilhável por link
#
# O estado da simulação vai codificado num único parâmetro "s" do endereço da página.
# Só entram chaves de uma lista fechada, e com tipos simples: um link editado à mão
# não consegue escrever em outras partes do session_state.
# =========================================================
CHAVES_GLOBAIS_LINK = (
    "valor_inicial_input", "prazo", "data_inicio", "data_fim",
    "taxa_custodia", "isencao_selic_10k", "modo",
)
CHAVES_DATA_LINK = ("data_inicio", "data_fim")
# Período máximo aceito (link ou tela): acima disso as contas dia a dia ficariam pesadas demais.
MAX_ANOS_PERIODO = 30


def data_aceitavel(d: date) -> bool:
    """Datas de um link: de 10 anos atrás até 30 anos à frente (como a tela permite)."""
    hoje = date.today()
    return hoje - timedelta(days=366 * 10) <= d <= hoje + timedelta(days=366 * MAX_ANOS_PERIODO)
PADRAO_CHAVE_PRODUTO = re.compile(
    r"^p\d{1,3}_(tipo|subtipo_tesouro|subtipo_lci_cdb|rotulo|cdi_manual|pct_cdi|ipca_pre|ipca_est|pre"
    r"|tesouro_selic_taxa|tesouro_selic_spread|tesouro_ipca_pre|tesouro_ipca_est|tesouro_pre|liq)$"
)


def _valor_simples(v: Any) -> bool:
    return isinstance(v, (str, int, float, bool)) and not (isinstance(v, str) and len(v) > 80)


def codifica_simulacao() -> str:
    estado: dict[str, Any] = {}
    for chave, valor in st.session_state.items():
        if chave in CHAVES_GLOBAIS_LINK or PADRAO_CHAVE_PRODUTO.match(chave):
            if isinstance(valor, date):
                valor = valor.isoformat()
            if _valor_simples(valor):
                estado[chave] = valor
    dados = {
        "produtos": [{"id": p["id"], "tipo": p["tipo"]} for p in st.session_state.produtos],
        "estado": dict(sorted(estado.items())),
    }
    bruto = json.dumps(dados, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return base64.urlsafe_b64encode(zlib.compress(bruto, 9)).decode("ascii").rstrip("=")


def restaura_simulacao() -> None:
    """Aplica o link uma única vez por sessão, antes de qualquer widget ser criado."""
    if st.session_state.get("_simulacao_lida"):
        return
    st.session_state._simulacao_lida = True
    codigo = st.query_params.get("s")
    if not codigo:
        return
    try:
        compactado = base64.urlsafe_b64decode(codigo + "=" * (-len(codigo) % 4))
        # Limite de tamanho descompactado: um link forjado não consegue inflar a memória.
        dados = json.loads(zlib.decompressobj().decompress(compactado, 20_000).decode("utf-8"))
        produtos = [
            {"id": int(p["id"]), "tipo": p["tipo"]}
            for p in dados["produtos"]
            if p.get("tipo") in TIPOS_PRODUTO
        ][:8]
        estado = dados.get("estado", {})
    except Exception:
        return  # link corrompido: abre a simulação padrão
    if not produtos:
        return
    st.session_state.produtos = produtos
    st.session_state.proximo_id_produto = max(p["id"] for p in produtos) + 1
    for chave, valor in estado.items():
        if not (chave in CHAVES_GLOBAIS_LINK or PADRAO_CHAVE_PRODUTO.match(chave)) or not _valor_simples(valor):
            continue
        if chave in CHAVES_DATA_LINK:
            try:
                valor = date.fromisoformat(valor)
            except (TypeError, ValueError):
                continue
            if not data_aceitavel(valor):
                continue  # data absurda num link forjado: fica a data padrão
        st.session_state[chave] = valor
    # Quem abre um link compartilhado quer ver o resultado sem precisar clicar em Simular.
    st.session_state._simular_auto = True


# =========================================================
# Textos didáticos (só leem resultados já calculados)
# =========================================================
FAIXAS_IR = [
    (0 if i == 0 else IR_REGRESSIVO[i - 1][0] + 1, limite, aliquota)
    for i, (limite, aliquota) in enumerate(IR_REGRESSIVO)
]


def _texto_faixa(i: int, inicio: int, fim: int) -> str:
    if i == len(FAIXAS_IR) - 1:
        return f"acima de {inicio - 1} dias"
    return f"até {fim} dias" if i == 0 else f"{inicio} a {fim} dias"


def texto_ir(dias: int) -> str:
    proxima = next(((inicio, aliquota) for inicio, _fim, aliquota in FAIXAS_IR if inicio > dias), None)
    if proxima:
        faltam = proxima[0] - dias
        dica = (
            f"Com mais {faltam} {'dia' if faltam == 1 else 'dias'} de prazo, o IR cai para "
            f"{formata_pct(proxima[1])}."
        )
    else:
        dica = "Você já está na menor alíquota."
    return (
        f"Prazo de {dias} dias: o CDB e o Tesouro pagam {formata_pct(aliquota_ir(dias))} de IR "
        f"sobre o rendimento. LCI, LCA, LIG e LCD não pagam IR. {dica}"
        + (f" {iof}" if (iof := texto_iof(dias)) else "")
    )


def texto_iof(dias: int) -> str:
    """Aviso do IOF para resgates antes de 30 dias. Vazio quando não há IOF."""
    aliquota = aliquota_iof(dias)
    if aliquota <= 0:
        return ""
    faltam = DIAS_ISENCAO_IOF - dias
    return (
        f"Como o resgate é antes de {DIAS_ISENCAO_IOF} dias, o CDB e o Tesouro pagam também "
        f"{formata_pct(aliquota)} de IOF sobre o rendimento, e o IR incide sobre o que sobra. "
        f"Com mais {faltam} {'dia' if faltam == 1 else 'dias'}, o IOF zera. "
        "LCI, LCA, LIG e LCD não pagam IOF porque só podem ser resgatadas depois da carência."
    )


def regua_ir_html(dias: int) -> str:
    """Régua com as faixas do IR regressivo e um marcador no prazo escolhido."""
    segmentos = []
    posicao = 0.0
    largura = 100 / len(FAIXAS_IR)
    for i, (inicio, fim, aliquota) in enumerate(FAIXAS_IR):
        ultimo = i == len(FAIXAS_IR) - 1
        fim_visual = inicio + 360 if ultimo else fim
        atual = inicio <= dias <= fim
        if atual:
            fracao = min(max((dias - inicio) / max(fim_visual - inicio, 1), 0.0), 1.0)
            posicao = (i + fracao) * largura
        faixa = f"acima de {inicio - 1} dias" if ultimo else (f"até {fim} dias" if i == 0 else f"{inicio} a {fim} dias")
        segmentos.append(
            f"<div class='regua-faixa{' atual' if atual else ''}'>"
            f"<b>{formata_pct(aliquota)}</b><span>{faixa}</span></div>"
        )

    proxima = next(((inicio, aliquota) for inicio, _fim, aliquota in FAIXAS_IR if inicio > dias), None)
    if proxima:
        faltam = proxima[0] - dias
        dica = (
            f"Com mais {faltam} {'dia' if faltam == 1 else 'dias'} de prazo, o IR cai para "
            f"{formata_pct(proxima[1])}."
        )
    else:
        dica = "Você já está na menor alíquota."
    return (
        "<div class='regua' role='img' aria-label='Faixas do imposto de renda e o prazo escolhido'>"
        f"<div class='regua-faixas'>{''.join(segmentos)}"
        f"<i class='regua-marcador' style='left:{posicao:.1f}%'></i></div>"
        f"<p class='regua-texto'>Prazo de {dias} dias: o CDB e o Tesouro pagam "
        f"{formata_pct(aliquota_ir(dias))} de IR sobre o rendimento. LCI, LCA, LIG e LCD não pagam IR. "
        f"<b>{dica}</b>{(' ' + html.escape(iof)) if (iof := texto_iof(dias)) else ''}</p></div>"
    )


def _descontos(linha: pd.Series) -> float:
    """IOF + IR + custódia de uma linha do resultado."""
    return linha.get("IOF", 0.0) + linha["IR"] + linha["Custódia B3"]


def _nomes_descontos(linha: pd.Series) -> str:
    nomes = []
    if linha.get("IOF", 0.0) > 0:
        nomes.append("o IOF")
    nomes.append("o IR")
    if linha["Custódia B3"] > 0:
        nomes.append("a custódia")
    return nomes[0] if len(nomes) == 1 else ", ".join(nomes[:-1]) + " e " + nomes[-1]


def explica_vencedor(df_ordenado: pd.DataFrame, tipo_por: dict[str, str]) -> str:
    """Uma frase com o motivo da vitória, montada a partir dos números já calculados."""
    melhor_linha = df_ordenado.iloc[0]
    nome = melhor_linha["Produto"]
    tipo = tipo_por.get(nome, "CDB")
    outros = df_ordenado.iloc[1:]
    if outros.empty:
        return f"Só há um produto na comparação. Adicione outro para ver a diferença."

    tributados = outros[[tipo_por.get(n) not in TIPOS_ISENTOS for n in outros["Produto"]]]
    taxa_vencedor = formata_pct(melhor_linha["Taxa Bruta a.a."])

    if tipo in TIPOS_ISENTOS and not tributados.empty:
        rival = tributados.iloc[0]
        if melhor_linha["Taxa Bruta a.a."] < rival["Taxa Bruta a.a."]:
            return (
                f"A {html.escape(nome)} ganhou porque a {tipo} não paga IR{' nem IOF' if rival.get('IOF', 0.0) > 0 else ''}. A taxa dela ({taxa_vencedor} ao ano) é "
                f"menor que a do {html.escape(str(rival['Produto']))} ({formata_pct(rival['Taxa Bruta a.a.'])}), mas o "
                f"{html.escape(str(rival['Produto']))} perde {html_moeda(_descontos(rival))} em descontos."
            )
        return f"A {html.escape(nome)} ganhou duas vezes: tem a maior taxa ({taxa_vencedor} ao ano) e ainda não paga IR."

    if tipo not in TIPOS_ISENTOS:
        descontos = _nomes_descontos(melhor_linha)
        isentos = [tipo_por.get(n) for n in outros["Produto"] if tipo_por.get(n) in TIPOS_ISENTOS]
        if isentos:
            return (
                f"O {html.escape(nome)} ganhou: mesmo descontando {descontos} "
                f"({html_moeda(_descontos(melhor_linha))}), a taxa de "
                f"{taxa_vencedor} ao ano rende mais que a isenção da {isentos[0]}."
            )
        return (
            f"O {html.escape(nome)} ganhou porque tem a maior taxa depois de descontar {descontos}: "
            f"{formata_pct(melhor_linha['Taxa Líquida a.a.'])} ao ano."
        )

    return f"A {html.escape(nome)} ganhou porque tem a maior taxa entre os produtos isentos de IR: {taxa_vencedor} ao ano."


def descreve_taxa(card: dict[str, Any], modo_atual: str) -> str:
    """Resumo da taxa informada em cada produto, em linguagem de prateleira de banco."""
    ss = st.session_state
    k = f"p{card['id']}"

    def pct(v: float | None) -> str:
        return formata_pct(pct_to_decimal(v)) if v is not None else "?"

    if modo_atual != "Informar taxa bruta":
        return f"{pct(ss.get(f'{k}_liq'))} ao ano líquido"
    tipo, subtipo = card["tipo"], card["subtipo"]
    if tipo == "TESOURO":
        if subtipo == "Tesouro Selic":
            return f"Selic + {pct(ss.get(f'{k}_tesouro_selic_spread'))}"
        if subtipo == "Tesouro IPCA+":
            return f"IPCA + {pct(ss.get(f'{k}_tesouro_ipca_pre'))}"
        return f"{pct(ss.get(f'{k}_tesouro_pre'))} ao ano"
    if subtipo == "CDI":
        return f"{pct(ss.get(f'{k}_pct_cdi'))} do CDI"
    if subtipo == "IPCA+":
        return f"IPCA + {pct(ss.get(f'{k}_ipca_pre'))}"
    return f"{pct(ss.get(f'{k}_pre'))} ao ano"


AJUDA_TIPO = (
    "LCI: Letra de Crédito Imobiliário, não paga IR para pessoa física e tem garantia do FGC. "
    "LCA: Letra de Crédito do Agronegócio, igual à LCI em IR e FGC. "
    "LIG: Letra Imobiliária Garantida, não paga IR e não tem FGC (a garantia é uma carteira de ativos). "
    "LCD: Letra de Crédito do Desenvolvimento, emitida por bancos de desenvolvimento, não paga IR e tem FGC. "
    "As quatro têm carência e não podem ser resgatadas antes dela. "
    "CDB: Certificado de Depósito Bancário, paga IR e tem garantia do FGC. "
    "Tesouro: título do governo federal, paga IR e taxa de custódia da B3."
)
AJUDA_INDEXADOR = (
    "CDI: acompanha os juros do dia a dia entre bancos, quase igual à Selic. "
    "Prefixado: taxa fixa combinada na compra. "
    "IPCA+: inflação do período mais uma taxa fixa."
)
AJUDA_TITULO = (
    "Prefixado: taxa fixa combinada na compra. IPCA+: inflação mais uma taxa fixa. "
    "Selic: acompanha a taxa básica de juros."
)

PRAZOS = {"6 meses": 6, "1 ano": 12, "2 anos": 24, "5 anos": 60, "Outra data": None}


# =========================================================
# Créditos, fontes e avisos (texto único usado no site e no PDF)
# =========================================================
AUTOR = "Glauco Vinícius Andrade de Melo"
ANO_DIREITOS = 2026
# Endereço do perfil no LinkedIn (https://...). Vazio: o nome aparece sem link.
LINKEDIN_URL = "https://www.linkedin.com/in/glaucomelo"
TEXTO_MARCA_CFP = "CFP® é marca registrada da FPSB, usada com autorização da Planejar."
CREDITOS_TEXTO = f"© {ANO_DIREITOS} {AUTOR}, CFP®. Todos os direitos reservados."

FONTES_DADOS = [
    ("CDI", "Banco Central do Brasil, Sistema Gerenciador de Séries (SGS), série 4389.", "https://dadosabertos.bcb.gov.br"),
    ("Meta Selic", "Banco Central do Brasil, SGS, série 432.", "https://dadosabertos.bcb.gov.br"),
    ("Calendário de dias úteis", "Feriados nacionais do calendário ANBIMA.", "https://www.anbima.com.br"),
    ("Datas das reuniões do Copom", "Calendário divulgado pelo Banco Central; além dele, datas estimadas.", "https://www.bcb.gov.br/controleinflacao/copom"),
    ("Imposto de renda", "Tabela regressiva de renda fixa (22,5%, 20%, 17,5% e 15%), conforme a Receita Federal.", "https://www.gov.br/receitafederal"),
    ("Custódia do Tesouro Direto", "Taxa de custódia da B3 e isenção do Tesouro Selic até R$ 10 mil.", "https://www.b3.com.br"),
    ("IOF", "Tabela regressiva para resgates antes de 30 dias (96% no 1º dia a 3% no 29º), Decreto 6.306/2007, art. 32.", "https://www.planalto.gov.br/ccivil_03/_ato2007-2010/2007/decreto/d6306.htm"),
]
AVISO_LEGAL = (
    "Esta é uma simulação com fins educativos. Não é recomendação de investimento, oferta nem promessa "
    "de rentabilidade. Confirme as condições reais com a instituição financeira antes de decidir. "
    "O assistente de chat usa inteligência artificial e pode errar: confira as informações importantes."
)
AVISO_PRIVACIDADE = (
    "O chat guarda as perguntas e as respostas, com e-mail, CPF, CNPJ e telefone mascarados, para "
    "melhorar o serviço. Não digite dados pessoais."
)


def _linkedin_valido() -> bool:
    return LINKEDIN_URL.startswith("https://")


def creditos_html() -> str:
    nome = html.escape(AUTOR)
    if _linkedin_valido():
        nome = (
            f"<a href='{html.escape(LINKEDIN_URL, quote=True)}' target='_blank' "
            f"rel='noopener noreferrer'>{nome}</a>"
        )
    return (
        "<div class='rodape'>"
        f"<p><b>Aviso:</b> {html.escape(AVISO_LEGAL)}</p>"
        f"<p><b>Privacidade:</b> {html.escape(AVISO_PRIVACIDADE)}</p>"
        f"<p class='creditos'>© {ANO_DIREITOS} {nome}, CFP®. Todos os direitos reservados.<br>"
        f"<span>{html.escape(TEXTO_MARCA_CFP)}</span></p>"
        "</div>"
    )


def fontes_html() -> str:
    itens = "".join(
        f"<li><b>{html.escape(t)}:</b> {html.escape(d)} "
        f"(<a href='{html.escape(u, quote=True)}' target='_blank' rel='noopener noreferrer'>fonte</a>)</li>"
        for t, d, u in FONTES_DADOS
    )
    return f"<ul>{itens}</ul>"


# =========================================================
# Interface Streamlit
#
# A página é montada em "áreas" criadas na ordem visual e preenchidas na ordem do
# cálculo: as opções avançadas aparecem embaixo, mas precisam ser lidas antes dos
# produtos, e o placar aparece em cima, mas só existe depois deles.
# =========================================================
if "produtos" not in st.session_state:
    st.session_state.produtos = [
        {"id": 1, "tipo": "LCI"},
        {"id": 2, "tipo": "CDB"},
        {"id": 3, "tipo": "TESOURO"},
    ]
    st.session_state.proximo_id_produto = 4
restaura_simulacao()

st.markdown(ESTILO_GLOBAL, unsafe_allow_html=True)

st.title("Bússola da Renda Fixa")
st.caption(
    "Compare LCI, CDB e Tesouro Direto depois do IR. Veja quanto sobra no bolso em cada aplicação, "
    "já descontados o IR e a custódia do Tesouro. É uma simulação, não uma recomendação de investimento."
)

area_perguntas = st.container(border=True, key="perguntas")
st.subheader("Escolha o que comparar")
st.caption(
    "Para cada produto, informe o tipo, como ele rende e a taxa que o banco oferece. "
    "Depois clique em Simular."
)
area_produtos = st.container()
area_avancado = st.container()
area_botao = st.container(key="botao_simular")
area_resumo = st.container(key="resumo")
area_placar = st.container()
area_graficos = st.container()
area_final = st.container()
area_rodape = st.container(key="rodape_site")

# O rodapé aparece sempre, inclusive antes de clicar em Simular.
with area_rodape:
    with st.expander("De onde vêm os dados"):
        st.markdown(fontes_html(), unsafe_allow_html=True)
    st.markdown(creditos_html(), unsafe_allow_html=True)

# ---------- Perguntas principais ----------
with area_perguntas:
    if "valor_inicial_input" not in st.session_state:
        st.session_state.valor_inicial_input = formata_moeda(100000.0)
    if "prazo" not in st.session_state:
        st.session_state.prazo = "1 ano"

    def _normaliza_valor_inicial() -> None:
        valor = parse_moeda_brl(st.session_state.valor_inicial_input)
        st.session_state.valor_inicial_input = formata_moeda(valor)

    c_valor, c_prazo = st.columns([1, 1.6])
    c_valor.text_input(
        "Quanto você quer aplicar?",
        key="valor_inicial_input",
        on_change=_normaliza_valor_inicial,
        help="Digite no formato R$ 0.000,00. Valores aproximados funcionam bem para comparar.",
    )
    valor_inicial = parse_moeda_brl(st.session_state.valor_inicial_input)

    escolha_prazo = c_prazo.segmented_control(
        "Por quanto tempo o dinheiro fica aplicado?",
        list(PRAZOS),
        key="prazo",
        help="Conta a partir de hoje. Em \"Outra data\" você escolhe o dia da aplicação e do resgate.",
    )
    meses = PRAZOS.get(escolha_prazo or "1 ano")

    if meses is None:
        if "data_inicio" not in st.session_state:
            st.session_state.data_inicio = date.today()
        if "data_fim" not in st.session_state:
            st.session_state.data_fim = date.today() + timedelta(days=366)
        c_ini, c_fim = st.columns(2)
        data_inicio = c_ini.date_input("Data da aplicação", key="data_inicio", format="DD/MM/YYYY")
        data_fim = c_fim.date_input("Data do resgate", key="data_fim", format="DD/MM/YYYY")
    else:
        data_inicio = date.today()
        data_fim = (pd.Timestamp(data_inicio) + pd.DateOffset(months=meses)).date()

    if (data_fim - data_inicio).days > 366 * MAX_ANOS_PERIODO:
        st.error(f"O período pode ter no máximo {MAX_ANOS_PERIODO} anos. Ajuste as datas da aplicação e do resgate.")
        st.stop()

    mostrar_tudo = st.toggle(
        "Mostrar opções avançadas",
        key="mostrar_tudo",
        help="Abre as opções de custódia, taxa líquida desejada e cenário do Copom.",
    )

# ---------- Opções avançadas (lidas antes dos produtos, exibidas depois deles) ----------
with area_avancado:
    with st.expander("Opções avançadas: custódia, taxa líquida desejada e Copom", expanded=mostrar_tudo):
        if "modo" not in st.session_state:
            st.session_state.modo = "Informar taxa bruta"
        modo = st.radio(
            "Como você quer informar as taxas?",
            ["Informar taxa bruta", "Informar taxa líquida desejada"],
            key="modo",
            help=(
                "Taxa bruta: a taxa anunciada pelo banco, antes do IR. "
                "Taxa líquida desejada: quanto você quer receber de verdade; o app calcula a taxa bruta necessária."
            ),
        )

        c_cust, c_isen = st.columns(2)
        taxa_custodia_aa = pct_to_decimal(
            numero(
                c_cust,
                "Taxa de custódia do Tesouro ao ano (%)",
                key="taxa_custodia",
                padrao=0.20,
                step=0.01,
                format="%.2f",
                help="Cobrada pela B3 sobre o valor aplicado no Tesouro Direto. Hoje é 0,20% ao ano.",
            )
        )
        if "isencao_selic_10k" not in st.session_state:
            st.session_state.isencao_selic_10k = True
        aplicar_isencao_selic_10k = c_isen.checkbox(
            "Tesouro Selic sem custódia até R$ 10 mil",
            key="isencao_selic_10k",
            help="Regra da B3 para o Tesouro Selic. Não muda nada no Prefixado e no IPCA+.",
        )

        st.markdown("**Cenário para a Selic (Copom)**")
        usar_trajetoria_copom = st.checkbox(
            "Simular mudanças da Selic reunião a reunião do Copom",
            value=False,
            key="usar_copom",
            help=(
                "Em vez de supor a Selic e o CDI parados até o resgate, você diz quanto a Selic "
                "muda em cada reunião. Vale só no modo de taxa bruta, para produtos ligados ao CDI "
                "e para o Tesouro Selic."
            ),
        )

        trajetoria_selic: Trajetoria | None = None
        reunioes_no_periodo: list[tuple[date, bool]] = []

        if usar_trajetoria_copom:
            reunioes_no_periodo = calendario_copom_no_periodo(data_inicio, data_fim)

            if modo != "Informar taxa bruta":
                st.caption("O cenário do Copom só vale no modo de taxa bruta.")
            elif not reunioes_no_periodo:
                st.caption("Nenhuma reunião do Copom prevista no período informado.")
            else:
                selic_atual = busca_selic_meta_aa()
                if selic_atual is None:
                    selic_atual = pct_to_decimal(
                        st.number_input(
                            "Selic de hoje (%)", value=14.00, step=0.05, format="%.2f", key="copom_selic_base"
                        )
                    )
                else:
                    st.caption(f"Selic de hoje (Banco Central): {formata_pct(selic_atual)} a.a.")

                st.caption(
                    "Datas sem \"(estimada)\" vêm do calendário oficial do Banco Central; as demais "
                    "seguem o ciclo de 45 dias. O CDI acompanha cada mudança da Selic."
                )

                if st.button("Zerar cenário de reuniões"):
                    for data_reuniao, _ in reunioes_no_periodo:
                        st.session_state.pop(f"copom_delta_{data_reuniao.isoformat()}", None)
                    st.rerun()

                ajustes: list[tuple[date, float]] = []
                nivel_acumulado = selic_atual
                colunas_copom = st.columns(3)
                for i, (data_reuniao, oficial) in enumerate(reunioes_no_periodo):
                    coluna = colunas_copom[i % 3]
                    sufixo = "" if oficial else " (estimada)"
                    delta_pct = coluna.number_input(
                        f"{data_reuniao:%d/%m/%Y}{sufixo}: mudança (pontos %)",
                        value=0.00,
                        step=0.25,
                        format="%.2f",
                        key=f"copom_delta_{data_reuniao.isoformat()}",
                        help="Ex.: -0,25 para um corte de 0,25 ponto; 0,50 para uma alta de meio ponto.",
                    )
                    delta = pct_to_decimal(delta_pct)
                    nivel_acumulado += delta
                    ajustes.append((data_reuniao, delta))
                    coluna.caption(f"Selic depois: {formata_pct(nivel_acumulado)} a.a.")

                trajetoria_selic = constroi_trajetoria(selic_atual, ajustes)

calendario_nome = CALENDARIO_PADRAO

try:
    DU = dias_uteis_bizdays(data_inicio, data_fim, calendario_nome)
except Exception as exc:
    st.error(f"Não foi possível carregar o calendário '{calendario_nome}' pelo bizdays. Detalhe: {exc}")
    st.stop()

DC = dias_corridos(data_inicio, data_fim)
ALIQUOTA = aliquota_ir(DC)

if DU <= 0:
    with area_placar:
        st.warning("A data do resgate precisa ser depois da data da aplicação.")
    st.stop()

trajetoria_cdi_global = (
    constroi_trajetoria_cdi(trajetoria_selic, busca_cdi_aa()) if trajetoria_selic else None
)

# ---------- Produtos ----------
cards: list[dict[str, Any]] = []
with area_produtos:
    with st.container():
        for produto in st.session_state.produtos:
            pid = produto["id"]
            key_prefix = f"p{pid}"

            with st.container(border=True, key=f"produto_{pid}"):
                c_tipo, c_rotulo, c_del = st.columns([1, 2.5, 0.7])
                tipo_key = f"{key_prefix}_tipo"
                tipo = c_tipo.selectbox(
                    "Tipo",
                    TIPOS_PRODUTO,
                    key=tipo_key,
                    on_change=_atualiza_rotulo_automatico,
                    args=(key_prefix,),
                    help=AJUDA_TIPO,
                    **({} if tipo_key in st.session_state else {"index": TIPOS_PRODUTO.index(produto["tipo"])}),
                )
                produto["tipo"] = tipo

                subtipo_key = _subtipo_key_padrao(key_prefix, tipo)
                if tipo == "TESOURO":
                    subtipo = c_tipo.selectbox(
                        "Título",
                        ["Tesouro Prefixado", "Tesouro IPCA+", "Tesouro Selic"],
                        key=subtipo_key,
                        on_change=_atualiza_rotulo_automatico,
                        args=(key_prefix,),
                        help=AJUDA_TITULO,
                    )
                else:
                    subtipo = c_tipo.selectbox(
                        "Rende conforme",
                        ["CDI", "Prefixado", "IPCA+"],
                        key=subtipo_key,
                        on_change=_atualiza_rotulo_automatico,
                        args=(key_prefix,),
                        help=AJUDA_INDEXADOR,
                    )

                rotulo_key = f"{key_prefix}_rotulo"
                if rotulo_key not in st.session_state:
                    st.session_state[rotulo_key] = rotulo_automatico(tipo, subtipo)
                rotulo = c_rotulo.text_input(
                    "Nome da oferta",
                    key=rotulo_key,
                    help="Muda sozinho quando você troca o tipo. Pode pôr o nome do banco, por exemplo \"CDB Banco X\".",
                )

                c_del.markdown("&nbsp;")
                pode_remover = len(st.session_state.produtos) > 1
                if c_del.button(
                    "Remover", key=f"{key_prefix}_remove", disabled=not pode_remover,
                    type="tertiary", icon=":material/close:",
                ):
                    st.session_state.produtos = [p for p in st.session_state.produtos if p["id"] != pid]
                    st.rerun()

                card_trajetoria: Trajetoria | None = None

                if modo == "Informar taxa bruta":
                    if tipo == "TESOURO":
                        taxa_aa = input_taxa_bruta_tesouro(st, subtipo, key_prefix)
                    else:
                        taxa_aa = input_taxa_bruta_lci_cdb(
                            st, tipo, subtipo, key_prefix,
                            default_pre=12.00 if eh_isento(tipo) else 14.00,
                            default_pct_cdi=90.00 if eh_isento(tipo) else 100.00,
                            default_ipca_pre=5.50 if eh_isento(tipo) else 6.00,
                        )

                    if usar_trajetoria_copom and trajetoria_selic:
                        if tipo != "TESOURO" and subtipo == "CDI":
                            percentual_cdi = pct_to_decimal(st.session_state[f"{key_prefix}_pct_cdi"])
                            card_trajetoria = aplica_percentual(trajetoria_cdi_global, percentual_cdi)
                        elif tipo == "TESOURO" and subtipo == "Tesouro Selic":
                            spread = pct_to_decimal(st.session_state[f"{key_prefix}_tesouro_selic_spread"])
                            card_trajetoria = aplica_spread(trajetoria_selic, spread)

                        if card_trajetoria is not None:
                            taxa_aa = taxa_efetiva_da_trajetoria(
                                data_inicio, data_fim, calendario_nome, card_trajetoria, DU
                            )
                            st.caption(f"Taxa efetiva pela trajetória do Copom: {formata_pct(taxa_aa)} a.a.")
                else:
                    taxa_liq = pct_to_decimal(
                        numero(
                            st,
                            "Quanto você quer receber por ano, já sem IR e custódia (%)",
                            key=f"{key_prefix}_liq",
                            padrao=12.00,
                            step=0.10,
                            format="%.2f",
                        )
                    )
                    taxa_aa = taxa_bruta_por_taxa_liquida(
                        tipo,
                        taxa_liq,
                        valor_inicial,
                        DU,
                        DC,
                        taxa_custodia_aa,
                        subtipo if tipo == "TESOURO" else "Tesouro Prefixado",
                        aplicar_isencao_selic_10k,
                    )

            cards.append(
                {
                    "id": pid,
                    "tipo": tipo,
                    "subtipo": subtipo,
                    "rotulo": rotulo,
                    "taxa_aa": taxa_aa,
                    "trajetoria": card_trajetoria,
                }
            )

        if st.button("Adicionar produto", icon=":material/add:"):
            novo_id = st.session_state.proximo_id_produto
            st.session_state.produtos.append({"id": novo_id, "tipo": "CDB"})
            st.session_state.proximo_id_produto = novo_id + 1
            st.rerun()

# ---------- Botão Simular ----------
# O resultado só aparece depois do clique. Guardamos a "assinatura" dos dados no momento do clique:
# se a pessoa mexer em qualquer campo depois, o resultado antigo some e o botão pede para simular de novo.
_extras_copom = {
    k: v for k, v in st.session_state.items()
    if (k == "usar_copom" or k.startswith("copom_")) and _valor_simples(v)
}
assinatura_atual = codifica_simulacao() + "|" + json.dumps(_extras_copom, sort_keys=True, default=str)

with area_botao:
    clicou = st.button("Simular", type="primary", icon=":material/play_arrow:", key="btn_simular")
if st.session_state.pop("_simular_auto", False):
    clicou = True
if clicou:
    st.session_state.sim_assinatura = assinatura_atual

if st.session_state.get("sim_assinatura") != assinatura_atual:
    with area_botao:
        if "sim_assinatura" in st.session_state:
            st.caption("Você mudou algum dado. Clique em Simular para atualizar o resultado.")
        else:
            st.caption("Confira os produtos e as taxas e clique em Simular para ver o resultado.")
    st.stop()

with area_resumo:
    k1, k2, k3 = st.columns(3)
    k1.metric("Dias corridos", DC, help=f"De {data_inicio:%d/%m/%Y} a {data_fim:%d/%m/%Y}.")
    k2.metric(
        "Dias úteis", DU,
        help=f"Os juros rendem só em dias úteis. Calendário {calendario_nome}, base de 252 dias por ano.",
    )
    k3.metric(
        "Alíquota IR", formata_pct(ALIQUOTA),
        help="Vale para CDB e Tesouro. LCI, LCA, LIG e LCD são isentas para pessoa física.",
    )
    if DU > 0:
        st.markdown(regua_ir_html(DC), unsafe_allow_html=True)

with area_placar:
    st.subheader("Resultado")

rotulos_finais = rotulos_unicos([card["rotulo"] for card in cards])
for card, rotulo_final in zip(cards, rotulos_finais):
    card["rotulo"] = rotulo_final

# Abaixo da carência o produto não pode ser resgatado: fica fora do cálculo, do ranking,
# dos gráficos e do PDF, e aparece só com o aviso e o atalho para o prazo mínimo.
ids_bloqueados = {
    card["id"]
    for card in cards
    if abaixo_da_carencia(card["tipo"], card.get("subtipo"), data_inicio, data_fim)
}
cards_bloqueados = [card for card in cards if card["id"] in ids_bloqueados]
cards_validos = [card for card in cards if card["id"] not in ids_bloqueados]


TITULO_AVISO_CARENCIA = "Sem liquidez neste prazo"
NOME_INDEXADOR = {"CDI": "% do CDI", "Prefixado": "prefixada", "IPCA+": "IPCA+"}


def aviso_carencia(card: dict[str, Any]) -> str:
    """Detalhe do aviso, sem o título: 'a LCI IPCA+ tem carência de 36 meses...'."""
    meses = carencia_meses(card["tipo"], card.get("subtipo"))
    liberacao = data_minima_resgate(data_inicio, meses)
    indexador = NOME_INDEXADOR.get(card.get("subtipo", ""), card.get("subtipo", ""))
    return (
        f"a {card['tipo']} {indexador} tem carência de {meses} meses e só pode ser resgatada "
        f"a partir de {liberacao:%d/%m/%Y}."
    )


def _simula_com_meses(meses: int, inicio: date) -> None:
    """Atalho do aviso de carência: refaz a simulação no prazo mínimo do produto."""
    atalho = next((rotulo for rotulo, m in PRAZOS.items() if m == meses), None)
    if atalho and inicio == date.today():
        st.session_state.prazo = atalho
    else:
        st.session_state.prazo = "Outra data"
        st.session_state.data_inicio = inicio
        st.session_state.data_fim = data_minima_resgate(inicio, meses)
    st.session_state._simular_auto = True


def botoes_carencia() -> None:
    for meses in sorted({carencia_meses(c["tipo"], c.get("subtipo")) for c in cards_bloqueados}):
        st.button(
            f"Ver simulação com {meses} meses",
            key=f"ver_carencia_{meses}",
            on_click=_simula_com_meses,
            args=(meses, data_inicio),
            icon=":material/event_repeat:",
        )


if not cards_validos:
    with area_placar:
        st.markdown(
            "<div class='porque'><p class='porque-titulo'>Nenhum produto pode ser resgatado nesse prazo</p>"
            + "".join(
                f"<p><b>{html.escape(c['rotulo'])}</b>: {TITULO_AVISO_CARENCIA.lower()}, {html.escape(aviso_carencia(c))}</p>"
                for c in cards_bloqueados
            )
            + "</div>",
            unsafe_allow_html=True,
        )
        botoes_carencia()
    st.stop()

resultados = [
    calcula_produto(
        card["tipo"],
        card["rotulo"],
        valor_inicial,
        card["taxa_aa"],
        DU,
        DC,
        taxa_custodia_aa,
        card.get("subtipo", "Tesouro Prefixado"),
        aplicar_isencao_selic_10k,
    )
    for card in cards_validos
]

df = pd.DataFrame(resultados).sort_values("Valor Líquido", ascending=False).reset_index(drop=True)
tipo_por_rotulo = {card["rotulo"]: card["tipo"] for card in cards}

cor_por_rotulo = cores_por_rotulo(cards)

# Borda colorida de cada cartão de produto conforme o tipo escolhido.
st.markdown(
    "<style>"
    + "".join(
        f".st-key-produto_{card['id']}{{border-left-color:{cor_por_rotulo[card['rotulo']]} !important;}}"
        for card in cards
    )
    + "</style>",
    unsafe_allow_html=True,
)

melhor = df.iloc[0]
frase_melhor = (
    f"Melhor alternativa pelo valor líquido: {melhor['Produto']} com "
    f"{formata_moeda(melhor['Valor Líquido'])} e taxa líquida de "
    f"{formata_pct(melhor['Taxa Líquida a.a.'])} a.a."
)


taxa_por_rotulo = {card["rotulo"]: descreve_taxa(card, modo) for card in cards}


def _linha_placar(linha: pd.Series) -> str:
    cor = cor_por_rotulo.get(linha["Produto"], COR_TIPO_PRODUTO["CDB"])
    maior_rendimento = melhor["Rendimento Líquido"]
    proporcao = linha["Rendimento Líquido"] / maior_rendimento if maior_rendimento > 0 else 0.0
    largura = min(max(proporcao, 0.0), 1.0) * 100
    rentabilidade = (linha["Rendimento Líquido"] / valor_inicial) if valor_inicial else 0.0

    diferenca = melhor["Valor Líquido"] - linha["Valor Líquido"]
    if linha["Produto"] == melhor["Produto"]:
        comparacao = "<span class='placar-diferenca'>melhor opção</span>"
    else:
        comparacao = f"<span class='placar-diferenca'>{html_moeda(diferenca)} a menos</span>"

    partes = [
        f"rendeu {formata_pct(rentabilidade)} no período",
        f"{formata_pct(linha['Taxa Líquida a.a.'])} a.a. líquido",
    ]
    if linha["IOF"] > 0:
        partes.append(f"IOF de {html_moeda(linha['IOF'])}")
    if linha["IR"] > 0:
        partes.append(f"IR de {html_moeda(linha['IR'])}")
    if linha["Custódia B3"] > 0:
        partes.append(f"custódia de {html_moeda(linha['Custódia B3'])}")

    return (
        "<li>"
        f"<span class='placar-nome'>{html.escape(linha['Produto'])}"
        f"<span class='placar-taxa'>{html.escape(taxa_por_rotulo.get(linha['Produto'], ''))}</span></span>"
        f"<span class='placar-liquido'>{html_moeda(linha['Valor Líquido'])}</span>"
        f"<span class='placar-barra' role='presentation'><i style='width:{largura:.1f}%;background:{cor}'></i></span>"
        f"<span class='placar-detalhe'>{comparacao}, {', '.join(partes)}</span>"
        "</li>"
    )


def _linha_bloqueada(card: dict[str, Any]) -> str:
    return (
        "<li class='placar-bloqueado'>"
        f"<span class='placar-nome'>{html.escape(card['rotulo'])}"
        f"<span class='placar-taxa'>{html.escape(taxa_por_rotulo.get(card['rotulo'], ''))}</span></span>"
        "<span class='placar-liquido'>sem valor</span>"
        f"<span class='placar-aviso'><b>{TITULO_AVISO_CARENCIA}:</b> {html.escape(aviso_carencia(card))}</span>"
        "</li>"
    )


# ---------- Equivalência: quanto cada produto precisaria pagar para empatar com a LCI ----------
frases_empate: list[str] = []
cards_lci = [card for card in cards_validos if eh_isento(card["tipo"])]
if cards_lci:
    base_lci = cards_lci[0]
    base_key_prefix = f"p{base_lci['id']}"
    taxa_liquida_lci = df.loc[df["Produto"] == base_lci["rotulo"], "Taxa Líquida a.a."].iloc[0]
    outros_cards = [card for card in cards_validos if card["id"] != base_lci["id"] and not eh_isento(card["tipo"])]
    indexador_lci = base_lci["subtipo"]

    # Cada concorrente é traduzido na linguagem do PRÓPRIO produto (% do CDI, IPCA + X%,
    # Selic + X% ou X% ao ano). Só entram na frase produtos que estão na comparação.
    def _ref_pct(chave: str) -> float | None:
        valor = st.session_state.get(chave)
        return pct_to_decimal(valor) if valor is not None else None

    for card in outros_cards:
        tipo = card["tipo"]
        eh_tesouro = tipo == "TESOURO"
        subtipo = card["subtipo"]
        k = f"p{card['id']}"

        taxa_equiv = taxa_bruta_por_taxa_liquida(
            tipo,
            taxa_liquida_lci,
            valor_inicial,
            DU,
            DC,
            taxa_custodia_aa,
            subtipo,
            aplicar_isencao_selic_10k,
        )

        alvo = None
        if modo == "Informar taxa bruta":
            if not eh_tesouro and subtipo == "CDI":
                cdi_ref = busca_cdi_aa() or _ref_pct(f"{k}_cdi_manual") or _ref_pct(f"{base_key_prefix}_cdi_manual")
                if cdi_ref:
                    alvo = f"<b>{formata_pct(percentual_sobre_indice(taxa_equiv, cdi_ref))} do CDI</b>"
            elif not eh_tesouro and subtipo == "IPCA+":
                ipca_ref = _ref_pct(f"{k}_ipca_est")
                if ipca_ref:
                    alvo = f"<b>IPCA + {formata_pct(spread_sobre_indice(taxa_equiv, ipca_ref))}</b>"
            elif eh_tesouro and subtipo == "Tesouro Selic":
                selic_ref = _ref_pct(f"{k}_tesouro_selic_taxa") or busca_selic_meta_aa()
                if selic_ref:
                    alvo = f"<b>Selic + {formata_pct(spread_sobre_indice(taxa_equiv, selic_ref))}</b>"
            elif eh_tesouro and subtipo == "Tesouro IPCA+":
                ipca_ref = _ref_pct(f"{k}_tesouro_ipca_est")
                if ipca_ref:
                    alvo = f"<b>IPCA + {formata_pct(spread_sobre_indice(taxa_equiv, ipca_ref))}</b>"
        if alvo is None:
            alvo = f"<b>{formata_pct(taxa_equiv)} ao ano</b> antes do IR"
        frases_empate.append(f"o {html.escape(card['rotulo'])} precisaria pagar {alvo}")

tem_iof = bool((df["IOF"] > 0).any())
descontos_resumo = "IOF, IR e custódia" if tem_iof else "IR e custódia"

with area_placar:
    cor_melhor = cor_por_rotulo.get(melhor["Produto"], COR_TIPO_PRODUTO["CDB"])
    st.markdown(
        "<div class='placar'>"
        # Frase completa para leitores de tela; visualmente o placar já diz o mesmo.
        f"<p class='placar-veredito' aria-label='{html.escape(frase_melhor)}'>"
        f"Aplicando {html_moeda(valor_inicial)} de {data_inicio:%d/%m/%Y} a {data_fim:%d/%m/%Y}, "
        "a melhor opção é</p>"
        f"<p class='placar-vencedor' style='color:{cor_melhor}'>{html.escape(melhor['Produto'])}</p>"
        f"<p class='placar-taxa-vencedor'>{html.escape(taxa_por_rotulo.get(melhor['Produto'], ''))}</p>"
        f"<p class='placar-valor'>{html_moeda(melhor['Valor Líquido'])} "
        f"<span>no resgate, já descontados {descontos_resumo}</span></p>"
        "<ol>" + "".join(_linha_placar(linha) for _, linha in df.iterrows())
        + "".join(_linha_bloqueada(card) for card in cards_bloqueados) + "</ol>"
        "</div>",
        unsafe_allow_html=True,
    )
    botoes_carencia()

    porque = f"<p>{explica_vencedor(df, tipo_por_rotulo)}</p>"
    if frases_empate:
        porque += (
            f"<p>Para empatar com a {html.escape(base_lci['rotulo'])}, "
            + "; ".join(frases_empate)
            + ".</p>"
        )
    st.markdown(
        f"<div class='porque'><p class='porque-titulo'>Por que este resultado?</p>{porque}</div>",
        unsafe_allow_html=True,
    )

    # Sem IOF (prazo de 30 dias ou mais), as colunas zeradas só poluiriam a tabela.
    styled = df.copy() if tem_iof else df.drop(columns=["IOF", "IOF %"])
    for c in ["Taxa Bruta a.a.", "Taxa Líquida a.a.", "IR %", "IOF %"]:
        if c in styled:
            styled[c] = styled[c].map(formata_pct)
    for c in ["Valor Bruto", "Rendimento Bruto", "IOF", "IR", "Custódia B3", "Valor Líquido", "Rendimento Líquido"]:
        if c in styled:
            styled[c] = styled[c].map(formata_moeda)

    with st.expander("Ver tabela comparativa completa"):
        st.dataframe(styled, width="stretch", hide_index=True)

# ---------- Gráficos ----------
FONTE_GRAFICO = dict(family="Instrument Sans, system-ui, sans-serif", color="#17233B")
COR_IR = "#C4473A"
COR_IOF = "#7A2335"
COR_CUSTODIA = "#E2A33B"

with area_graficos:
    st.subheader("Para onde vai o rendimento")
    st.caption("A barra inteira é o rendimento bruto. O que fica colorido é o que sobra para você.")

    ordem = df.iloc[::-1]  # melhor em cima
    fig_destino = go.Figure()
    fig_destino.add_trace(
        go.Bar(
            y=ordem["Produto"], x=ordem["Rendimento Líquido"], orientation="h",
            name="Fica com você",
            showlegend=False,  # a cor muda por produto; a legenda mostraria só uma delas
            marker_color=[cor_por_rotulo.get(n, COR_TIPO_PRODUTO["CDB"]) for n in ordem["Produto"]],
            text=[formata_moeda(v) for v in ordem["Rendimento Líquido"]],
            textposition="inside", insidetextanchor="start", textfont=dict(color="#FFFFFF"),
            hovertemplate="Fica com você: R$ %{x:,.2f}<extra></extra>",
        )
    )
    if tem_iof:
        fig_destino.add_trace(
            go.Bar(
                y=ordem["Produto"], x=ordem["IOF"], orientation="h", name="IOF",
                marker_color=COR_IOF, hovertemplate="IOF: R$ %{x:,.2f}<extra></extra>",
            )
        )
    fig_destino.add_trace(
        go.Bar(
            y=ordem["Produto"], x=ordem["IR"], orientation="h", name="Imposto de renda",
            marker_color=COR_IR, hovertemplate="IR: R$ %{x:,.2f}<extra></extra>",
        )
    )
    fig_destino.add_trace(
        go.Bar(
            y=ordem["Produto"], x=ordem["Custódia B3"], orientation="h", name="Custódia do Tesouro",
            marker_color=COR_CUSTODIA, hovertemplate="Custódia: R$ %{x:,.2f}<extra></extra>",
        )
    )
    fig_destino.update_layout(
        barmode="stack",
        height=110 + 56 * len(ordem),
        separators=",.",
        font=FONTE_GRAFICO,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0, traceorder="normal"),
        margin=dict(l=10, r=10, t=40, b=10),
        plot_bgcolor="#FFFFFF",
        bargap=0.35,
        xaxis=dict(title="Rendimento bruto (R$)", tickformat=",.0f", gridcolor="#EEF3F7", zeroline=False),
        yaxis=dict(automargin=True),
    )
    st.plotly_chart(fig_destino, width="stretch", config={"displayModeBar": False})

    st.subheader("Evolução do valor líquido")

    serie = serie_temporal_cache(
        valor_inicial=valor_inicial,
        assinatura=assinatura_produtos(cards_validos),
        data_inicio=data_inicio,
        data_fim=data_fim,
        calendario_nome=calendario_nome,
        taxa_custodia_aa=taxa_custodia_aa,
        aplicar_isencao_selic_10k=aplicar_isencao_selic_10k,
    )

    tickvals, ticktext = gera_ticks_meses_pt(data_inicio, data_fim)

    fig_valor_liquido = go.Figure()
    for nome_produto, grupo in serie.groupby("Produto", sort=False):
        fig_valor_liquido.add_trace(
            go.Scatter(
                x=grupo["Data"],
                y=grupo["Valor Líquido"],
                name=nome_produto,
                mode="lines",
                line=dict(width=2.2, shape="spline", smoothing=0.6, color=cor_por_rotulo.get(nome_produto)),
                hovertemplate="R$ %{y:,.2f}<extra></extra>",
            )
        )

    topo_eixo = serie["Valor Líquido"].max() * 1.005 if not serie.empty else valor_inicial + 1
    fig_valor_liquido.update_layout(
        height=400,
        hovermode="x unified",
        separators=",.",
        font=FONTE_GRAFICO,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0, title_text=""),
        margin=dict(l=10, r=10, t=40, b=10),
        plot_bgcolor="#FFFFFF",
        yaxis=dict(
            title="Valor líquido (R$)", range=[valor_inicial, topo_eixo], tickformat=",.0f",
            gridcolor="#EEF3F7", zeroline=False,
        ),
        xaxis=dict(
            tickmode="array", tickvals=tickvals, ticktext=ticktext, hoverformat="%d/%m/%Y",
            showgrid=False, linecolor="#D9E1EA",
        ),
    )
    st.plotly_chart(fig_valor_liquido, width="stretch", config={"displayModeBar": False})

# ---------- Compartilhar, baixar, metodologia ----------
codigo_simulacao = codifica_simulacao()
if st.query_params.get("s") != codigo_simulacao:
    st.query_params["s"] = codigo_simulacao

with area_final:
    st.subheader("Guardar ou compartilhar")
    url_base = getattr(getattr(st, "context", None), "url", None)
    if url_base:
        st.caption("Copie o link abaixo: quem abrir vê esta mesma simulação.")
        st.code(f"{str(url_base).split('?')[0]}?s={codigo_simulacao}", language=None)
    else:
        st.caption(
            "O endereço desta página já guarda a simulação. Copie da barra do navegador e envie: "
            "quem abrir vê os mesmos valores, prazo e produtos."
        )

    csv_bytes = df.to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig")

    col_csv, col_pdf = st.columns(2)
    with col_csv:
        st.download_button(
            "Baixar resultado em CSV",
            data=csv_bytes,
            file_name="bussola_renda_fixa.csv",
            mime="text/csv",
            icon=":material/table:",
        )
    with col_pdf:
        try:
            produtos_pdf = []
            for _, linha in df.iterrows():
                rentabilidade = (linha["Rendimento Líquido"] / valor_inicial) if valor_inicial else 0.0
                detalhe = [
                    f"rendeu {formata_pct(rentabilidade)} no período",
                    f"{formata_pct(linha['Taxa Líquida a.a.'])} a.a. líquido",
                ]
                if linha["IOF"] > 0:
                    detalhe.append(f"IOF de {formata_moeda(linha['IOF'])}")
                if linha["IR"] > 0:
                    detalhe.append(f"IR de {formata_moeda(linha['IR'])}")
                if linha["Custódia B3"] > 0:
                    detalhe.append(f"custódia de {formata_moeda(linha['Custódia B3'])}")
                produtos_pdf.append(
                    tuple(
                        {
                            "nome": linha["Produto"],
                            "cor": cor_por_rotulo.get(linha["Produto"], COR_TIPO_PRODUTO["CDB"]),
                            "valor_liquido_fmt": formata_moeda(linha["Valor Líquido"]),
                            "diferenca_fmt": formata_moeda(melhor["Valor Líquido"] - linha["Valor Líquido"]),
                            "detalhe": ", ".join(detalhe),
                            "rendimento_liquido": float(linha["Rendimento Líquido"]),
                            "rendimento_liquido_fmt": formata_moeda(linha["Rendimento Líquido"]),
                            "iof": float(linha["IOF"]),
                            "ir": float(linha["IR"]),
                            "custodia": float(linha["Custódia B3"]),
                        }.items()
                    )
                )
            explicacao_pdf = [html_para_texto(explica_vencedor(df, tipo_por_rotulo))]
            if frases_empate:
                explicacao_pdf.append(
                    html_para_texto(
                        f"Para empatar com a {base_lci['rotulo']}, " + "; ".join(frases_empate) + "."
                    )
                )
            faixas_pdf = tuple(
                (inicio, fim, formata_pct(aliquota), _texto_faixa(i, inicio, fim))
                for i, (inicio, fim, aliquota) in enumerate(FAIXAS_IR)
            )
            pdf_bytes = pdf_cache(
                styled,
                {
                    "valor_inicial": formata_moeda(valor_inicial),
                    "data_inicio": f"{data_inicio:%d/%m/%Y}",
                    "data_fim": f"{data_fim:%d/%m/%Y}",
                    "du": str(DU),
                    "dc": str(DC),
                    "aliquota": formata_pct(ALIQUOTA),
                    "melhor": frase_melhor,
                    "descontos": descontos_resumo,
                },
                produtos=tuple(produtos_pdf),
                bloqueados=tuple(
                    tuple(
                        {
                            "nome": card["rotulo"],
                            "taxa": taxa_por_rotulo.get(card["rotulo"], ""),
                            "aviso": f"{TITULO_AVISO_CARENCIA}: {aviso_carencia(card)}",
                        }.items()
                    )
                    for card in cards_bloqueados
                ),
                explicacao=tuple(explicacao_pdf),
                faixas_ir=faixas_pdf,
                texto_ir=texto_ir(DC),
                creditos={
                    "direitos": CREDITOS_TEXTO,
                    "linkedin": LINKEDIN_URL if _linkedin_valido() else "",
                    "linkedin_rotulo": "LinkedIn",
                    "fontes": [(t, d) for t, d, _u in FONTES_DADOS],
                    "aviso": AVISO_LEGAL,
                    "marca": TEXTO_MARCA_CFP,
                },
            )
        except Exception as exc:
            # O PDF é um extra: uma falha aqui não pode derrubar a comparação inteira.
            st.caption(f"Não foi possível gerar o PDF nesta configuração. Detalhe: {exc}")
        else:
            st.download_button(
                "Baixar resultado em PDF",
                data=pdf_bytes,
                file_name="bussola_renda_fixa.pdf",
                mime="application/pdf",
                icon=":material/picture_as_pdf:",
            )

    with st.expander("Como o cálculo é feito"):
        st.markdown(
            """
            - **Calendário:** cálculo de dias úteis via `bizdays`, sempre pelo calendário ANBIMA.
            - **Base anual:** 252 dias úteis.
            - **Prazo:** pelos atalhos, conta a partir de hoje; em "Outra data", entre as datas informadas.
            - **LCI, LCA, LIG e LCD:** isentas de IR para pessoa física (na LCD, alíquota zero).
            - **Carência:** se o resgate cai antes do prazo mínimo do produto, ele fica sem valor no
              resultado, com o aviso de que não tem liquidez nesse prazo. LCI: 6 meses (% do CDI e
              prefixada) e 36 meses (IPCA+). LCA: 6 meses e 12 meses (IPCA+). LIG: 24 meses e
              36 meses (IPCA+). LCD: 12 meses. Normas: Res. CMN 4.410/2015, 5.006/2022, 5.001/2022 e
              5.169/2024.
            - **CDB:** IR regressivo sobre o rendimento bruto.
            - **Tesouro Direto:** IR regressivo sobre o rendimento bruto e taxa de custódia B3 pró-rata diária.
            - **IOF (resgate antes de 30 dias):** CDB e Tesouro pagam IOF regressivo sobre o rendimento,
              de 96% no 1º dia a 3% no 29º, e zero a partir do 30º dia (Decreto 6.306/2007, art. 32).
              O IR incide sobre o rendimento que sobra depois do IOF. A LCI fica de fora porque a
              carência mínima impede o resgate nesse prazo.
            - **Tesouro Selic:** opção para aplicar isenção de custódia até R\\$ 10 mil por CPF.
            - **Indexador CDI:** percentual informado aplicado sobre o CDI anualizado (base 252), buscado
              automaticamente no Banco Central (série SGS 4389), com contingência para Meta Selic - 0,10 p.p.
            - **Indexador Selic (Tesouro):** Meta Selic (série SGS 432, buscada automaticamente) composta com a
              taxa adicional (ágio/deságio) informada.
            - **Indexador IPCA+:** taxa prefixada composta com o IPCA estimado informado pelo usuário.
            - **Trajetória Selic (Copom), parâmetro avançado:** quando ativada, substitui a Selic/CDI
              constante por uma trajetória construída reunião a reunião do Copom, com ajustes de
              ±0,25 p.p. (ou múltiplos) informados pelo usuário. O CDI é projetado acompanhando
              integralmente as variações da Selic, mantendo o spread atual entre os dois. Aplica-se
              apenas no modo "Informar taxa bruta", a produtos indexados a CDI e ao Tesouro Selic;
              os demais indexadores não são afetados. As datas das reuniões seguem o calendário
              oficial divulgado pelo Banco Central quando disponível; além dele, são estimadas por
              ciclo de 45 dias.
            - **Modo offline:** definir a variável de ambiente `COMPARA_RF_OFFLINE=1` desativa as
              buscas ao Banco Central e usa apenas entrada manual — útil em rede corporativa onde
              `api.bcb.gov.br` é bloqueado.
            - **Limitação:** para Tesouro Prefixado/IPCA+ vendido antes do vencimento, o app não modela marcação a mercado.
            """
        )

    # Diagnóstico de conexão: a classe da exceção diz qual dos três problemas é.
    diag = diagnostico()
    if diag or modo_offline():
        with st.expander("Diagnóstico de conexão (Banco Central)"):
            if modo_offline():
                st.caption(f"`{VAR_OFFLINE}` ativo: buscas ao BCB desativadas, use entrada manual.")
            for codigo, mensagem in diag.items():
                st.caption(f"Série SGS {codigo}: {mensagem}")
            st.caption(
                "SSLError → falta a CA corporativa (defina `REQUESTS_CA_BUNDLE`). "
                "ProxyError/ConnectTimeout → proxy bloqueando (defina `HTTPS_PROXY`). "
                "HTTPError → indisponibilidade do próprio BCB."
            )
