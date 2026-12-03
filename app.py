from __future__ import annotations

import html
from datetime import date, timedelta
from typing import Any

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from core.calculos import (
    aliquota_ir,
    calcula_produto,
    percentual_sobre_indice,
    spread_sobre_indice,
    taxa_bruta_por_taxa_liquida,
    taxa_composta,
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

st.set_page_config(page_title="Comparador LCI x CDB x Tesouro", layout="wide")

TAXA_CUSTODIA_TESOURO_AA_PADRAO = 0.002  # 0,20% a.a.

COR_TIPO_PRODUTO = {
    "LCI": "#0B8A4E",
    "CDB": "#005CA9",
    "TESOURO": "#6D3FD6",
}

# Tons para quando há mais de um produto do mesmo tipo (ex.: duas ofertas de CDB):
# o gráfico e o placar continuam dizendo "isto é um CDB" pela família de cor.
TONS_TIPO_PRODUTO = {
    "LCI": ["#0B8A4E", "#5DB98A", "#08623A"],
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

/* Aviso que só faz sentido no celular, onde a barra lateral começa fechada */
.st-key-aviso_celular { display: none; }
@media (max-width: 640px) {
  .st-key-aviso_celular { display: block; }
  [data-testid="stMainBlockContainer"] { padding: 1.25rem 1rem 6rem; }
  .st-key-resumo [data-testid="stMetricValue"] { font-size: 1.25rem; }
}

/* Barra lateral */
[data-testid="stSidebar"] h3 { font-size: 1.05rem !important; }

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
.placar-liquido { font-weight: 600; text-align: right; white-space: nowrap; }
.placar-barra { grid-column: 2 / span 2; height: 0.55rem; background: var(--nevoa); border-radius: 2px; }
.placar-barra i { display: block; height: 100%; border-radius: 2px; }
.placar-detalhe { grid-column: 2 / span 2; font-size: 0.85rem; line-height: 1.45; color: var(--tinta-suave); }
.placar-diferenca { font-weight: 600; color: var(--tinta); }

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
    """Uma cor por produto, na família de cor do tipo (verde LCI, azul CDB, roxo Tesouro)."""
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


@st.cache_data(show_spinner=False)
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


@st.cache_data(show_spinner=False)
def pdf_cache(tabela_exibicao: pd.DataFrame, resumo: dict[str, str]) -> bytes:
    return gerar_pdf_comparativo(tabela_exibicao, resumo)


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
                coluna.number_input(
                    f"{produto} - CDI a.a. (%)",
                    value=13.90,
                    step=0.05,
                    format="%.4f",
                    key=f"{key_prefix}_cdi_manual",
                )
            )
        else:
            coluna.caption(f"CDI vigente (Banco Central): {formata_pct(cdi_aa)} a.a.")
        percentual_cdi = coluna.number_input(
            f"{produto} - % do CDI",
            value=default_pct_cdi,
            step=1.00,
            format="%.2f",
            key=f"{key_prefix}_pct_cdi",
        )
        return cdi_aa * pct_to_decimal(percentual_cdi)

    if indexador == "IPCA+":
        prefixada = coluna.number_input(
            f"{produto} - taxa prefixada (%)",
            value=default_ipca_pre,
            step=0.10,
            format="%.4f",
            key=f"{key_prefix}_ipca_pre",
        )
        ipca_estimado = coluna.number_input(
            f"{produto} - IPCA estimado (%)",
            value=4.50,
            step=0.10,
            format="%.4f",
            key=f"{key_prefix}_ipca_est",
        )
        return taxa_composta(pct_to_decimal(prefixada), pct_to_decimal(ipca_estimado))

    taxa = coluna.number_input(
        f"{produto} - taxa bruta a.a. (%)",
        value=default_pre,
        step=0.10,
        format="%.4f",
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
        selic_informada = coluna.number_input(
            "Tesouro Selic - taxa Selic (%)",
            value=selic_default_pct,
            step=0.05,
            format="%.4f",
            key=f"{key_prefix}_tesouro_selic_taxa",
        )
        spread = coluna.number_input(
            "Tesouro Selic - taxa adicional (%)",
            value=0.0739,
            step=0.0001,
            format="%.4f",
            key=f"{key_prefix}_tesouro_selic_spread",
        )
        return taxa_composta(pct_to_decimal(selic_informada), pct_to_decimal(spread))

    if produto_tesouro == "Tesouro IPCA+":
        prefixada = coluna.number_input(
            "Tesouro IPCA+ - taxa prefixada (%)",
            value=6.00,
            step=0.10,
            format="%.4f",
            key=f"{key_prefix}_tesouro_ipca_pre",
        )
        ipca_estimado = coluna.number_input(
            "Tesouro IPCA+ - IPCA estimado (%)",
            value=4.50,
            step=0.10,
            format="%.4f",
            key=f"{key_prefix}_tesouro_ipca_est",
        )
        return taxa_composta(pct_to_decimal(prefixada), pct_to_decimal(ipca_estimado))

    taxa = coluna.number_input(
        "Tesouro Prefixado - taxa bruta a.a. (%)",
        value=14.00,
        step=0.10,
        format="%.4f",
        key=f"{key_prefix}_tesouro_pre",
    )
    return pct_to_decimal(taxa)


# =========================================================
# Interface Streamlit
# =========================================================
st.markdown(ESTILO_GLOBAL, unsafe_allow_html=True)

st.title("Comparador LCI x CDB x Tesouro Direto")
st.caption(
    "Veja quanto sobra no bolso em cada aplicação, já descontados o IR regressivo e a "
    "custódia do Tesouro, contando os dias úteis pelo calendário ANBIMA."
)
with st.container(key="aviso_celular"):
    st.info("Valor, datas e modo de comparação ficam no menu **»** no alto, à esquerda.")

with st.sidebar:
    st.subheader("Sua aplicação")

    if "valor_inicial_input" not in st.session_state:
        st.session_state.valor_inicial_input = formata_moeda(100000.0)

    def _normaliza_valor_inicial() -> None:
        valor = parse_moeda_brl(st.session_state.valor_inicial_input)
        st.session_state.valor_inicial_input = formata_moeda(valor)

    st.text_input(
        "Valor inicial",
        key="valor_inicial_input",
        on_change=_normaliza_valor_inicial,
        help="Formato: R$ 0.000,00",
    )
    valor_inicial = parse_moeda_brl(st.session_state.valor_inicial_input)

    data_inicio = st.date_input("Data da aplicação", value=date.today(), format="DD/MM/YYYY")

    modo_vencimento = st.radio(
        "Definir vencimento por",
        ["Data de vencimento", "Dias corridos"],
        index=0,
    )
    if modo_vencimento == "Data de vencimento":
        data_fim = st.date_input(
            "Data de vencimento/resgate",
            value=date.today() + timedelta(days=366),
            format="DD/MM/YYYY",
        )
    else:
        dias_corridos_informados = st.number_input(
            "Dias corridos a partir da aplicação",
            min_value=1,
            value=366,
            step=1,
        )
        data_fim = data_inicio + timedelta(days=int(dias_corridos_informados))

    aplicar_isencao_selic_10k = st.checkbox(
        "Aplicar isenção de custódia até R$ 10 mil para Tesouro Selic",
        value=True,
        help="A regra é aplicável ao Tesouro Selic. Para Prefixado e IPCA+, o checkbox não altera a base.",
    )
    taxa_custodia_aa = pct_to_decimal(
        st.number_input("Taxa de custódia Tesouro a.a. (%)", value=0.20, step=0.01, format="%.4f")
    )

    modo = st.radio("Modo de comparação", ["Informar taxa bruta", "Informar taxa líquida desejada"], index=0)

    st.divider()
    st.subheader("Parâmetro avançado: trajetória Selic (Copom)")
    usar_trajetoria_copom = st.checkbox(
        "Estimar decisões do Copom reunião a reunião",
        value=False,
        help=(
            "Substitui a Selic/CDI constante por uma trajetória construída reunião a reunião. "
            "Aplica-se apenas no modo 'Informar taxa bruta', a produtos indexados a CDI e ao "
            "Tesouro Selic."
        ),
    )

    trajetoria_selic: Trajetoria | None = None
    reunioes_no_periodo: list[tuple[date, bool]] = []

    if usar_trajetoria_copom:
        reunioes_no_periodo = calendario_copom_no_periodo(data_inicio, data_fim)

        if modo != "Informar taxa bruta":
            st.caption("A trajetória só é aplicada no modo 'Informar taxa bruta'.")
        elif not reunioes_no_periodo:
            st.caption("Nenhuma reunião do Copom prevista no período informado.")
        else:
            selic_atual = busca_selic_meta_aa()
            if selic_atual is None:
                selic_atual = pct_to_decimal(
                    st.number_input(
                        "Selic vigente (%)", value=14.00, step=0.05, format="%.2f", key="copom_selic_base"
                    )
                )
            else:
                st.caption(f"Selic vigente (Banco Central): {formata_pct(selic_atual)} a.a.")

            st.caption(
                "Datas sem indicação '(estimada)' vêm do calendário oficial divulgado pelo BC; "
                "as demais são estimadas por ciclo de 45 dias. O CDI é projetado acompanhando "
                "integralmente as variações da Selic, mantendo o spread atual entre os dois."
            )

            if st.button("Zerar cenário de reuniões"):
                for data_reuniao, _ in reunioes_no_periodo:
                    st.session_state.pop(f"copom_delta_{data_reuniao.isoformat()}", None)
                st.rerun()

            ajustes: list[tuple[date, float]] = []
            nivel_acumulado = selic_atual
            for data_reuniao, oficial in reunioes_no_periodo:
                sufixo = "" if oficial else " (estimada)"
                delta_pct = st.number_input(
                    f"{data_reuniao:%d/%m/%Y}{sufixo} — variação (p.p.)",
                    value=0.00,
                    step=0.25,
                    format="%.2f",
                    key=f"copom_delta_{data_reuniao.isoformat()}",
                )
                delta = pct_to_decimal(delta_pct)
                nivel_acumulado += delta
                ajustes.append((data_reuniao, delta))
                st.caption(f"Selic projetada após a reunião: {formata_pct(nivel_acumulado)} a.a.")

            trajetoria_selic = constroi_trajetoria(selic_atual, ajustes)

    # Diagnóstico de conexão: a classe da exceção diz qual dos três problemas é.
    diag = diagnostico()
    if diag or modo_offline():
        st.divider()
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

calendario_nome = CALENDARIO_PADRAO

try:
    DU = dias_uteis_bizdays(data_inicio, data_fim, calendario_nome)
except Exception as exc:
    st.error(f"Não foi possível carregar o calendário '{calendario_nome}' pelo bizdays. Detalhe: {exc}")
    st.stop()

DC = dias_corridos(data_inicio, data_fim)
ALIQUOTA = aliquota_ir(DC)

with st.container(key="resumo"):
    k1, k2, k3 = st.columns(3)
    k1.metric("Dias corridos", DC)
    k2.metric("Dias úteis", DU, help=f"Calendário {calendario_nome}, base de 252 dias úteis por ano.")
    k3.metric("Alíquota IR", formata_pct(ALIQUOTA), help="CDB e Tesouro. A LCI é isenta para pessoa física.")

if DU <= 0:
    st.warning("Informe uma data final posterior à data inicial.")
    st.stop()

trajetoria_cdi_global = (
    constroi_trajetoria_cdi(trajetoria_selic, busca_cdi_aa()) if trajetoria_selic else None
)

# O placar aparece logo abaixo do resumo, antes dos cartões de produto, para que a
# resposta fique visível sem rolar a página. É preenchido mais abaixo, depois do cálculo.
st.subheader("Resultado")
area_placar = st.container()

st.subheader("Produtos comparados")

if "produtos" not in st.session_state:
    st.session_state.produtos = [
        {"id": 1, "tipo": "LCI"},
        {"id": 2, "tipo": "CDB"},
        {"id": 3, "tipo": "TESOURO"},
    ]
    st.session_state.proximo_id_produto = 4

if st.button("Adicionar produto", icon=":material/add:"):
    novo_id = st.session_state.proximo_id_produto
    st.session_state.produtos.append({"id": novo_id, "tipo": "CDB"})
    st.session_state.proximo_id_produto = novo_id + 1
    st.rerun()

cards: list[dict[str, Any]] = []
for produto in st.session_state.produtos:
    pid = produto["id"]
    key_prefix = f"p{pid}"

    with st.container(border=True, key=f"produto_{pid}"):
        c_tipo, c_rotulo, c_del = st.columns([1, 2.5, 0.7])
        tipo = c_tipo.selectbox(
            "Tipo",
            ["LCI", "CDB", "TESOURO"],
            index=["LCI", "CDB", "TESOURO"].index(produto["tipo"]),
            key=f"{key_prefix}_tipo",
            on_change=_atualiza_rotulo_automatico,
            args=(key_prefix,),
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
            )
        else:
            subtipo = c_tipo.selectbox(
                "Indexador",
                ["CDI", "Prefixado", "IPCA+"],
                key=subtipo_key,
                on_change=_atualiza_rotulo_automatico,
                args=(key_prefix,),
            )

        rotulo_key = f"{key_prefix}_rotulo"
        if rotulo_key not in st.session_state:
            st.session_state[rotulo_key] = rotulo_automatico(tipo, subtipo)
        rotulo = c_rotulo.text_input(
            "Rótulo (identificação da oferta)",
            key=rotulo_key,
            help="O rótulo é atualizado automaticamente ao trocar tipo ou indexador; edite livremente para personalizar.",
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
                    default_pre=12.00 if tipo == "LCI" else 14.00,
                    default_pct_cdi=90.00 if tipo == "LCI" else 100.00,
                    default_ipca_pre=5.50 if tipo == "LCI" else 6.00,
                )

            if usar_trajetoria_copom and trajetoria_selic:
                if tipo in ("LCI", "CDB") and subtipo == "CDI":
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
                st.number_input(
                    "Taxa líquida a.a. (%)",
                    value=12.00,
                    step=0.10,
                    format="%.4f",
                    key=f"{key_prefix}_liq",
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

rotulos_finais = rotulos_unicos([card["rotulo"] for card in cards])
for card, rotulo_final in zip(cards, rotulos_finais):
    card["rotulo"] = rotulo_final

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
    for card in cards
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
    if linha["IR"] > 0:
        partes.append(f"IR de {html_moeda(linha['IR'])}")
    if linha["Custódia B3"] > 0:
        partes.append(f"custódia de {html_moeda(linha['Custódia B3'])}")

    return (
        "<li>"
        f"<span class='placar-nome'>{html.escape(linha['Produto'])}</span>"
        f"<span class='placar-liquido'>{html_moeda(linha['Valor Líquido'])}</span>"
        f"<span class='placar-barra' role='presentation'><i style='width:{largura:.1f}%;background:{cor}'></i></span>"
        f"<span class='placar-detalhe'>{comparacao}, {', '.join(partes)}</span>"
        "</li>"
    )


with area_placar:
    cor_melhor = cor_por_rotulo.get(melhor["Produto"], COR_TIPO_PRODUTO["CDB"])
    st.markdown(
        "<div class='placar'>"
        # Frase completa para leitores de tela; visualmente o placar já diz o mesmo.
        f"<p class='placar-veredito' aria-label='{html.escape(frase_melhor)}'>"
        f"Aplicando {html_moeda(valor_inicial)} de {data_inicio:%d/%m/%Y} a {data_fim:%d/%m/%Y}, "
        "a melhor opção é</p>"
        f"<p class='placar-vencedor' style='color:{cor_melhor}'>{html.escape(melhor['Produto'])}</p>"
        f"<p class='placar-valor'>{html_moeda(melhor['Valor Líquido'])} "
        "<span>no resgate, já descontados IR e custódia</span></p>"
        "<ol>" + "".join(_linha_placar(linha) for _, linha in df.iterrows()) + "</ol>"
        "</div>",
        unsafe_allow_html=True,
    )

    styled = df.copy()
    for c in ["Taxa Bruta a.a.", "Taxa Líquida a.a.", "IR %"]:
        styled[c] = styled[c].map(formata_pct)
    for c in ["Valor Bruto", "Rendimento Bruto", "IR", "Custódia B3", "Valor Líquido", "Rendimento Líquido"]:
        styled[c] = styled[c].map(formata_moeda)

    with st.expander("Ver tabela comparativa completa"):
        st.dataframe(styled, width="stretch", hide_index=True)

st.subheader("Evolução do valor líquido")

serie = serie_temporal_cache(
    valor_inicial=valor_inicial,
    assinatura=assinatura_produtos(cards),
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
    font=dict(family="Instrument Sans, system-ui, sans-serif", color="#17233B"),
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
st.plotly_chart(fig_valor_liquido, width="stretch")

st.subheader("Equivalência em relação à LCI")

cards_lci = [card for card in cards if card["tipo"] == "LCI"]

if not cards_lci:
    st.caption("Adicione um produto do tipo LCI para ver a equivalência.")
else:
    base_lci = cards_lci[0]
    base_key_prefix = f"p{base_lci['id']}"
    taxa_liquida_lci = df.loc[df["Produto"] == base_lci["rotulo"], "Taxa Líquida a.a."].iloc[0]
    outros_cards = [card for card in cards if card["id"] != base_lci["id"]]

    if not outros_cards:
        st.caption("Adicione outro produto para comparar a equivalência com a LCI.")
    else:
        indexador_lci = base_lci["subtipo"]

        # Tesouro segue o indexador da LCI de referência para a bisseção, como no modelo original
        # (comparação "traduzida" para a linguagem do indexador da LCI, independentemente do
        # título específico escolhido para cada card de Tesouro).
        subtipo_tesouro_ref = None
        if modo == "Informar taxa bruta":
            if indexador_lci == "CDI":
                subtipo_tesouro_ref = "Tesouro Selic"
            elif indexador_lci == "IPCA+":
                subtipo_tesouro_ref = "Tesouro IPCA+"

        cdi_aa_ref = None
        selic_ref = None
        ipca_ref = None

        if modo == "Informar taxa bruta" and indexador_lci == "CDI":
            cdi_aa_ref = busca_cdi_aa()
            if cdi_aa_ref is None:
                manual_key = f"{base_key_prefix}_cdi_manual"
                if manual_key in st.session_state:
                    cdi_aa_ref = pct_to_decimal(st.session_state[manual_key])

            selic_ref = busca_selic_meta_aa()
            if selic_ref is None:
                for card in outros_cards:
                    manual_key = f"p{card['id']}_tesouro_selic_taxa"
                    if manual_key in st.session_state:
                        selic_ref = pct_to_decimal(st.session_state[manual_key])
                        break
        elif modo == "Informar taxa bruta" and indexador_lci == "IPCA+":
            ipca_key = f"{base_key_prefix}_ipca_est"
            if ipca_key in st.session_state:
                ipca_ref = pct_to_decimal(st.session_state[ipca_key])

        colunas_equiv = st.columns(len(outros_cards))
        for coluna, card in zip(colunas_equiv, outros_cards):
            tipo = card["tipo"]
            eh_tesouro = tipo == "TESOURO"
            subtipo_bissecao = subtipo_tesouro_ref if (eh_tesouro and subtipo_tesouro_ref) else card["subtipo"]

            taxa_equiv = taxa_bruta_por_taxa_liquida(
                tipo,
                taxa_liquida_lci,
                valor_inicial,
                DU,
                DC,
                taxa_custodia_aa,
                subtipo_bissecao,
                aplicar_isencao_selic_10k,
            )

            rotulo_produto = subtipo_tesouro_ref if (eh_tesouro and subtipo_tesouro_ref) else card["rotulo"]
            rotulo_metric = f"{rotulo_produto} bruto equivalente à LCI"
            valor_metric = formata_pct(taxa_equiv)

            if cdi_aa_ref and not eh_tesouro:
                rotulo_metric = f"{card['rotulo']} equivalente à LCI"
                valor_metric = f"{formata_pct(percentual_sobre_indice(taxa_equiv, cdi_aa_ref))} do CDI"
            elif selic_ref and eh_tesouro:
                rotulo_metric = "Tesouro Selic equivalente à LCI"
                valor_metric = f"Selic + {formata_pct(spread_sobre_indice(taxa_equiv, selic_ref))}"
            elif ipca_ref:
                rotulo_metric = f"{rotulo_produto} equivalente à LCI"
                valor_metric = f"IPCA + {formata_pct(spread_sobre_indice(taxa_equiv, ipca_ref))}"

            coluna.metric(rotulo_metric, valor_metric)

with st.expander("Detalhes metodológicos"):
    st.markdown(
        """
        - **Calendário:** cálculo de dias úteis via `bizdays`, sempre pelo calendário ANBIMA.
        - **Base anual:** 252 dias úteis.
        - **Vencimento:** informado por data ou por quantidade de dias corridos a partir da aplicação.
        - **LCI:** considerada isenta de IR para pessoa física.
        - **CDB:** IR regressivo sobre o rendimento bruto.
        - **Tesouro Direto:** IR regressivo sobre o rendimento bruto e taxa de custódia B3 pró-rata diária.
        - **Tesouro Selic:** opção para aplicar isenção de custódia até R$ 10 mil por CPF.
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

csv_bytes = df.to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig")

col_csv, col_pdf = st.columns(2)
with col_csv:
    st.download_button(
        "Baixar resultado em CSV",
        data=csv_bytes,
        file_name="comparativo_lci_cdb_tesouro.csv",
        mime="text/csv",
    )
with col_pdf:
    try:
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
            },
        )
    except Exception as exc:
        # O PDF é um extra: uma falha aqui não pode derrubar a comparação inteira.
        st.caption(f"Não foi possível gerar o PDF nesta configuração. Detalhe: {exc}")
    else:
        st.download_button(
            "Baixar resultado em PDF",
            data=pdf_bytes,
            file_name="comparativo_lci_cdb_tesouro.pdf",
            mime="application/pdf",
        )
