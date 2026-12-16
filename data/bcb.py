"""Séries SGS do Banco Central, com degradação previsível em rede corporativa.

Decisões de projeto e o motivo de cada uma:

* `requests` no lugar de `urllib.request` — urllib respeita HTTP_PROXY/HTTPS_PROXY mas não
  faz autenticação NTLM/Kerberos de proxy, que é o padrão em rede corporativa brasileira.
  requests trata credenciais na URL do proxy, respeita NO_PROXY de forma consistente e lê
  REQUESTS_CA_BUNDLE nativamente.

* A função cacheada LEVANTA exceção em vez de devolver None. `st.cache_data` não cacheia
  exceções — então o sucesso fica 6 h em cache e a falha é retentada no próximo rerun. Na
  versão anterior o None entrava no cache e condenava o app à entrada manual por 6 horas,
  mesmo depois que a rede voltasse.

* `verify` sai de variável de ambiente, para resolver o CERTIFICATE_VERIFY_FAILED de
  inspeção TLS (Zscaler/Netskope/Fortinet) sem recorrer a `verify=False`.

* Timeout separado em conexão e leitura: falhar a conexão em 3 s degrada muito mais rápido
  que o timeout único de 5 s por série, que congelava a UI por até 10 s no primeiro load.

* O erro fica registrado em `st.session_state` para o expander de diagnóstico. A classe da
  exceção distingue os três cenários que exigem soluções diferentes: SSLError (falta a CA
  corporativa), ProxyError/ConnectTimeout (proxy bloqueando) e HTTPError (BCB fora do ar).
"""

from __future__ import annotations

import logging
import os

import requests
import streamlit as st

from core.formato import pct_to_decimal

CODIGO_SGS_SELIC_META = 432  # Meta Selic definida pelo Copom (% a.a.)
CODIGO_SGS_CDI_ANUALIZADO = 4389  # CDI anualizado, base 252 (% a.a.)

TIMEOUT_CONEXAO_S = 3
TIMEOUT_LEITURA_S = 5
TTL_CACHE_S = 6 * 3600

CHAVE_DIAGNOSTICO = "diag_bcb"
VAR_OFFLINE = "COMPARA_RF_OFFLINE"


class FalhaSGS(Exception):
    """Falha ao obter uma série do SGS. Levantada para NÃO entrar no cache."""


def modo_offline() -> bool:
    return os.environ.get(VAR_OFFLINE, "").strip().lower() in {"1", "true", "sim", "yes"}


def _bundle_certificados() -> str | bool:
    return os.environ.get("REQUESTS_CA_BUNDLE") or os.environ.get("SSL_CERT_FILE") or True


def _registra_diagnostico(codigo_serie: int, mensagem: str) -> None:
    try:
        st.session_state.setdefault(CHAVE_DIAGNOSTICO, {})[codigo_serie] = mensagem
    except Exception:
        # Fora do runtime do Streamlit (ex.: testes) não há session_state.
        pass


def limpa_diagnostico() -> None:
    try:
        st.session_state[CHAVE_DIAGNOSTICO] = {}
    except Exception:
        pass


def diagnostico() -> dict[int, str]:
    try:
        return dict(st.session_state.get(CHAVE_DIAGNOSTICO, {}))
    except Exception:
        return {}


@st.cache_data(ttl=TTL_CACHE_S, show_spinner=False)
def _busca_sgs(codigo_serie: int) -> float:
    """Valor mais recente da série, em decimal (ex.: 0.14 para 14%). Levanta FalhaSGS."""
    url = (
        f"https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo_serie}"
        "/dados/ultimos/1?formato=json"
    )
    try:
        resposta = requests.get(
            url,
            timeout=(TIMEOUT_CONEXAO_S, TIMEOUT_LEITURA_S),
            verify=_bundle_certificados(),
        )
        resposta.raise_for_status()
        dados = resposta.json()
        return pct_to_decimal(float(dados[-1]["valor"].replace(",", ".")))
    except Exception as exc:
        # O detalhe (proxy, caminhos) vai só para o log do servidor; o visitante vê o tipo do erro.
        logging.getLogger(__name__).warning("Falha ao buscar a série %s: %s", codigo_serie, exc)
        raise FalhaSGS(type(exc).__name__) from exc


def busca_taxa_sgs_bcb(codigo_serie: int) -> float | None:
    if modo_offline():
        _registra_diagnostico(codigo_serie, f"modo offline ({VAR_OFFLINE} ativo)")
        return None
    try:
        return _busca_sgs(codigo_serie)
    except FalhaSGS as exc:
        _registra_diagnostico(codigo_serie, str(exc))
        return None


def busca_selic_meta_aa() -> float | None:
    return busca_taxa_sgs_bcb(CODIGO_SGS_SELIC_META)


def busca_cdi_aa() -> float | None:
    cdi = busca_taxa_sgs_bcb(CODIGO_SGS_CDI_ANUALIZADO)
    if cdi is not None:
        return cdi
    selic = busca_selic_meta_aa()
    if selic is not None:
        return max(selic - pct_to_decimal(0.10), 0.0)
    return None
