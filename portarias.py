#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
portarias.py
Agente autônomo de monitoramento diário de portarias publicadas no Diário Oficial
do Estado de Pernambuco (DOE-PE / CEPE) referentes à Secretaria Estadual de
Educação e às Regionais de Educação (GRE) de Caruaru e Agreste Centro Norte.

Estratégia:
  1. Baixar o PDF completo do diário oficial do dia diretamente do S3 público
     da CEPE: .../1/arquivos/resumoDiario/YYYY-MM-DD/YYYY-MM-DD.pdf
  2. Extrair o texto do PDF com pypdf (fallback pdfplumber).
  3. Buscar no texto as portarias das Regionais de Educação GRE Caruaru e
     GRE Agreste Centro Norte.
  4. Se o PDF do dia não estiver disponível (HTTP 404/403), o script registra
     o fato no log e segue sem abortar, gerando um relatório vazio com a
     devida nota.

Gera relatório Markdown em ~/portaria/portaria_YYYY-MM-DD.md
e log de auditoria em ~/portaria/portaria_agent.log.
Sem APIs pagas nem chave de acesso.
"""

import os
import sys
import re
import time
import random
import logging
import datetime
import io
import site

# Garante pacotes instalados em --user (requests, bs4, pypdf, pdfplumber)
# mesmo quando rodado por interpretadores que desabilitam o user-site.
_USER_SITE = site.getusersitepackages()
if _USER_SITE and _USER_SITE not in sys.path and os.path.isdir(_USER_SITE):
    sys.path.insert(0, _USER_SITE)

import requests
from bs4 import BeautifulSoup
from urllib3.util.retry import Retry
from requests.adapters import HTTPAdapter

HOME = os.path.join(os.path.expanduser("~"), "portaria")
LOG_FILE = os.path.join(HOME, "portaria_agent.log")
REPORT_FILE_TPL = os.path.join(HOME, "portaria_{date}.md")

# Diário Oficial de Pernambuco (CEPE) — fonte oficial.
DOE_BASE = "https://diariooficial.cepe.com.br"
# PDF do resumo diário disponível diretamente no S3 público da CEPE:
# https://cepebr-prod.s3.sa-east-1.amazonaws.com/1/arquivos/resumoDiario/YYYY-MM-DD/YYYY-MM-DD.pdf
DOE_S3_BASE = "https://cepebr-prod.s3.sa-east-1.amazonaws.com/1/arquivos/resumoDiario"

# Datas da busca (hoje no DOE-PE).
TODAY = datetime.date.today()
TODAY_ISO = TODAY.strftime("%Y-%m-%d")   # 2026-11-24 (para URL do S3)
TODAY_BR = TODAY.strftime("%d/%m/%Y")    # 24/11/2026 (para exibição)

USER_AGENTS = [
    # Chrome
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    # Firefox
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:124.0) Gecko/20100101 Firefox/124.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:124.0) Gecko/20100101 Firefox/124.0",
    "Mozilla/5.0 (X11; Linux x86_64; rv:124.0) Gecko/20100101 Firefox/124.0",
    # Safari
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Mobile/15E148 Safari/604.1",
]

# Regionais alvo.
GRE_TARGETS = ["GRE CARUARU", "GRE AGRESTE CENTRO NORTE"]


def setup_logging():
    logger = logging.getLogger("portarias")
    logger.setLevel(logging.INFO)
    if logger.handlers:
        return logger
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    fh = logging.FileHandler(LOG_FILE, encoding="utf-8")
    fh.setFormatter(fmt)
    logger.addHandler(fh)
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    logger.addHandler(sh)
    return logger


logger = setup_logging()


def random_ua():
    return random.choice(USER_AGENTS)


def human_delay():
    time.sleep(random.uniform(1.5, 4.0))


def build_session():
    sess = requests.Session()
    retry = Retry(
        total=3,
        backoff_factor=1,  # 2s, 4s, 8s entre tentativas
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset(["GET"]),
        raise_on_status=False,
    )
    adapter = HTTPAdapter(max_retries=retry)
    sess.mount("http://", adapter)
    sess.mount("https://", adapter)
    sess.headers.update(
        {
            "Accept": "application/pdf, */*",
            "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8",
            "Connection": "keep-alive",
        }
    )
    return sess


def baixar_jornal(session, data_iso=TODAY_ISO):
    """
    Baixa o jornal completo do DOE-PE diretamente do S3 público.
    Retorna (bytes_pdf, nome_arquivo, erro). Nunca levanta exceção.
    """
    url = f"{DOE_S3_BASE}/{data_iso}/{data_iso}.pdf"
    nome = f"jornal-{data_iso}.pdf"
    logger.info("Baixando jornal do DOE-PE (S3): %s", url)
    last_exc = None
    for attempt in range(1, 4):
        try:
            headers = {"User-Agent": random_ua()}
            resp = session.get(url, headers=headers, timeout=60)
            if resp.status_code == 200 and resp.content:
                ct = resp.headers.get("Content-Type", "")
                if "pdf" in ct.lower() or resp.content[:4] == b"%PDF":
                    logger.info("Jornal baixado: %s (%d bytes)", nome, len(resp.content))
                    return resp.content, nome, None
                logger.warning("  -> HTTP 200 mas Content-Type não é PDF: %s", ct)
                last_exc = Exception(f"Content-Type não é PDF: {ct}")
            elif resp.status_code == 404:
                logger.warning("Jornal de %s não encontrado no S3 (HTTP 404).", data_iso)
                return None, nome, "nao_encontrado"
            else:
                logger.warning("  -> HTTP %s em %s (tentativa %d/3)",
                               resp.status_code, url, attempt)
                last_exc = Exception(f"HTTP {resp.status_code}")
        except Exception as exc:
            last_exc = exc
            logger.warning("  -> erro %s em %s (tentativa %d/3): %s",
                           type(exc).__name__, url, attempt, exc)
        if attempt < 3:
            time.sleep(2 ** attempt)  # backoff 2s, 4s, 8s
    return None, nome, str(last_exc)


def extrair_texto_pdf(pdf_bytes):
    """Extrai texto de um PDF em bytes com pypdf (fallback pdfplumber)."""
    texto = None
    erro = None
    try:
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(pdf_bytes))
        texto = "\n".join((p.extract_text() or "") for p in reader.pages)
    except Exception as exc:
        erro = f"pypdf: {exc}"
        logger.debug("pypdf falhou: %s", exc)

    if not texto or not texto.strip():
        try:
            import pdfplumber
            with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
                texto = "\n".join((p.extract_text() or "") for p in pdf.pages)
        except Exception as exc:
            if erro:
                erro += f"; pdfplumber: {exc}"
            else:
                erro = f"pdfplumber: {exc}"
            logger.debug("pdfplumber falhou: %s", exc)

    return texto or "", erro


def limpa_texto(texto):
    if not texto:
        return ""
    texto = re.sub(r"\n{3,}", "\n\n", texto)
    texto = re.sub(r"[ \t]{2,}", " ", texto)
    return texto.strip()


def extrai_portarias_das_gre(texto):
    """
    Busca no texto do diário as portarias vinculadas às Regionais de Educação
    alvo (GRE Caruaru e GRE Agreste Centro Norte).
    Retorna lista de dicts {titulo, snippet, conteudo}.
    """
    resultados = []
    if not texto:
        return resultados

    linhas = texto.split("\n")
    indices_alvo = []
    for i, linha in enumerate(linhas):
        upper = linha.upper()
        if any(g in upper for g in GRE_TARGETS):
            indices_alvo.append(i)

    if not indices_alvo:
        return resultados

    usado = set()
    for idx in indices_alvo:
        if idx in usado:
            continue
        inicio = max(0, idx - 40)
        inicio_portaria = inicio
        for j in range(idx, max(inicio, idx - 40) - 1, -1):
            if re.search(r'(?i)portaria', linhas[j]):
                inicio_portaria = j
                break
        fim = min(len(linhas), idx + 30)
        bloco = "\n".join(linhas[inicio_portaria:fim])
        bloco = limpa_texto(bloco)
        if len(bloco) < 20:
            continue
        titulo = "(sem título)"
        m = re.search(r'(?i)(portaria[^\n]{0,160})', bloco)
        if m:
            titulo = limpa_texto(m.group(1))[:200]
        chave = bloco[:120]
        if chave in usado:
            continue
        usado.add(chave)
        resultados.append({
            "titulo": titulo or "(sem título)",
            "snippet": bloco[:400],
            "conteudo": bloco,
        })
        for k in range(inicio_portaria, fim):
            usado.add(k)

    return resultados


def main():
    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    report_path = REPORT_FILE_TPL.format(date=TODAY.isoformat())

    logger.info("=== Início da execução %s ===", now_str)
    logger.info("Fonte oficial: Diário Oficial de Pernambuco (CEPE) - %s", DOE_BASE)
    logger.info("Data alvo: %s (%s)", TODAY_BR, TODAY_ISO)
    session = build_session()

    pdf_bytes, nome, erro = baixar_jornal(session)

    portarias = []
    if erro == "nao_encontrado":
        logger.info("Jornal de %s não encontrado no S3. Nenhuma portaria extraída.", TODAY_ISO)
    elif erro:
        logger.warning("Não foi possível baixar o jornal de %s: %s", TODAY_ISO, erro)
    elif pdf_bytes:
        human_delay()
        texto, err_extrair = extrair_texto_pdf(pdf_bytes)
        if err_extrair:
            logger.warning("Extração de texto do PDF %s: %s", nome, err_extrair)
        portarias = extrai_portarias_das_gre(texto)
        logger.info("PDF '%s' processado: %d bloco(s) de portaria das GREs alvo",
                    nome, len(portarias))
    else:
        logger.warning("Nenhum PDF obtido para %s.", TODAY_ISO)

    # Deduplicação por título
    seen = set()
    entries = []
    for p in portarias:
        chave = p["titulo"].lower()
        if chave in seen:
            continue
        seen.add(chave)
        entries.append(p)

    # Gera relatório Markdown
    lines = []
    lines.append("# Relatório Diário de Portarias")
    lines.append("")
    lines.append(f"**Data e hora da execução:** {now_str}")
    lines.append("")
    lines.append(f"**Fonte oficial:** Diário Oficial do Estado de Pernambuco (DOE-PE / CEPE)")
    lines.append(f"- {DOE_BASE}")
    lines.append(f"- PDF: {DOE_S3_BASE}/{TODAY_ISO}/{TODAY_ISO}.pdf")
    lines.append(f"- Data da edição: {TODAY_BR}")
    lines.append(f"Total de portarias encontradas (após deduplicação): {len(entries)}")
    lines.append("")
    lines.append("## Regionais buscadas")
    for g in GRE_TARGETS:
        lines.append(f"- {g}")
    lines.append("")
    lines.append("## Portarias")
    lines.append("")

    if not entries:
        lines.append("_Nenhuma portaria das Regionais de Educação alvo encontrada na edição de hoje._")
        lines.append("")
        if erro == "nao_encontrado":
            lines.append(f"_Nota: o jornal de {TODAY_BR} ({TODAY_ISO}) não foi encontrado no S3 da CEPE. "
                         "A edição pode ainda não ter sido publicada._")
        elif erro:
            lines.append(f"_Nota: não foi possível baixar o PDF do diário de {TODAY_BR} ({erro})._")
        else:
            lines.append(f"_Nota: o PDF do diário de {TODAY_BR} foi processado, mas não contém portarias das GREs alvo._")
    else:
        for idx, e in enumerate(entries, start=1):
            lines.append(f"### {idx}. {e['titulo']}")
            lines.append("")
            lines.append(f"- **Fonte:** DOE-PE, edição {TODAY_BR} (PDF do jornal oficial)")
            lines.append(f"- **Regional:** {' / '.join(GRE_TARGETS)}")
            lines.append("")
            lines.append("**Conteúdo da portaria:**")
            lines.append("")
            lines.append(e["conteudo"])
            lines.append("")
            lines.append("---")
            lines.append("")

    lines.append("")
    lines.append(f"_Relatório gerado automaticamente por portarias.py em {now_str}_")

    with open(report_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    logger.info("Relatório salvo em: %s (%d portaria(s))", report_path, len(entries))
    logger.info("=== Fim da execução ===")
    return report_path, len(entries), erro


if __name__ == "__main__":
    try:
        path, total, erro = main()
        status = "nao_encontrado" if erro == "nao_encontrado" else ("erro" if erro else "ok")
        print(f"[{status}] relatório gerado em {path} com {total} portaria(s).")
        if erro:
            print(f"Observação: {erro}", file=sys.stderr)
    except Exception as exc:  # nunca aborta silenciosamente
        logger.exception("Erro não tratado na execução: %s", exc)
        print(f"ERRO: {exc}", file=sys.stderr)
        sys.exit(1)
