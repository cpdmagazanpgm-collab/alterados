#!/usr/bin/env python3
"""Separa relatórios RMS por DEPARTAMENTO: Grupo Líder e Supermercado.

Interface: python src/separar_departamentos.py
Terminal:  python src/separar_departamentos.py relatorio.pdf --tipo supermercado --saida pasta_destino

Dependência: PyMuPDF (requirements.txt). O arquivo de entrada é somente lido.
"""
from __future__ import annotations

import argparse
import csv
import os
import queue
import re
import shutil
import statistics
import sys
import tempfile
import threading
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from capa_ods import atualizar_capa

try:
    import pymupdf as fitz
except ImportError:
    fitz = None

MINIMO, MAXIMO = 201, 228
DEPARTAMENTOS_MAGAZAN = tuple(range(MINIMO, MAXIMO + 1))
DEPARTAMENTOS_SUPERMERCADO = (100, 102, 103, 104, 110, 300, 500)
CONFIGURACOES = {
    "magazan": {
        "titulo": "Alterados Grupo Líder",
        "pasta": "Alterados_Grupo_Lider",
        "departamentos": DEPARTAMENTOS_MAGAZAN,
        "descricao": "Departamentos 201 a 228",
    },
    "supermercado": {
        "titulo": "Alterados Supermercado",
        "pasta": "Alterados_Supermercado",
        "departamentos": DEPARTAMENTOS_SUPERMERCADO,
        "descricao": "Somente 100, 102, 103, 104, 110, 300 e 500",
    },
}
CODIGO_NOME = re.compile(r"^(\d{3})\s*-\s*(.+)$")
EAN = re.compile(r"^\d{13}$")
PRODUTO = re.compile(r"^\d{7}-\d\s+")
FONTES = {
    "Courier": "cour", "Courier-Bold": "cobo",
    "Courier-Oblique": "coit", "Courier-BoldOblique": "cobi",
    "Helvetica": "helv", "Helvetica-Bold": "hebo",
    "Helvetica-Oblique": "heit", "Helvetica-BoldOblique": "hebi",
    "Times-Roman": "tiro", "Times-Bold": "tibo",
    "Times-Italic": "tiit", "Times-BoldItalic": "tibi",
}


class ErroRelatorio(Exception):
    """Formato incompatível ou falha de conferência, sem publicar saída parcial."""


class Cancelado(Exception):
    pass


def normalizar(texto: str) -> str:
    texto = unicodedata.normalize("NFD", texto)
    return " ".join("".join(c for c in texto if not unicodedata.combining(c)).split()).upper()


def nome_seguro(texto: str) -> str:
    texto = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " - ", texto)
    texto = re.sub(r"\s+", " ", texto).strip(" .")[:110].rstrip(" .")
    return texto or "SEM_NOME"


@dataclass(frozen=True)
class Trecho:
    texto: str
    x: float
    y: float
    tamanho: float
    fonte: str
    cor: int


@dataclass
class Linha:
    trechos: list[Trecho]
    y: float

    def textos(self) -> list[str]:
        return [t.texto.strip() for t in sorted(self.trechos, key=lambda t: t.x)
                if t.texto.strip()]

    def assinatura(self) -> tuple[str, ...]:
        # Conferência de TODOS os campos, incluindo zeros, códigos e preços.
        return tuple(" ".join(self.textos()).split())

    def dados(self) -> bool:
        itens = sorted(self.trechos, key=lambda t: t.x)
        # Uma referência também pode ter 13 dígitos; EAN é a primeira coluna.
        return bool(itens and EAN.fullmatch(itens[0].texto.strip()))


@dataclass
class Secao:
    codigo: int
    nome: str
    rotulo: Linha
    cabecalhos: list[Linha] = field(default_factory=list)
    linhas: list[Linha] = field(default_factory=list)
    primeiro_y: float | None = None


@dataclass
class Departamento:
    codigo: int
    nome: str
    rotulo: Linha
    secoes: list[Secao] = field(default_factory=list)
    paginas_origem: set[int] = field(default_factory=set)

    def linhas(self) -> list[Linha]:
        return [linha for secao in self.secoes for linha in secao.linhas]


@dataclass
class Modelo:
    largura: float
    altura: float
    cabecalho: list[Linha]
    legenda_secao: list[Linha]
    departamento_y: float
    secao_y: float
    contador_x: float
    contador_y: float
    contador_tamanho: float
    contador_fonte: str
    passo: float = 6.8


def conferir_cancelamento(evento: threading.Event | None) -> None:
    if evento is not None and evento.is_set():
        raise Cancelado("Operação cancelada. Nenhum resultado parcial foi publicado.")


def ler_linhas(pagina) -> list[Linha]:
    trechos = []
    # Alguns campos do RMS têm uma caixa de recorte ligeiramente menor que o
    # texto. Desativar esse filtro preserva a última letra do fornecedor etc.
    flags = fitz.TEXTFLAGS_DICT & ~fitz.TEXT_MEDIABOX_CLIP
    for bloco in pagina.get_text("dict", flags=flags)["blocks"]:
        if bloco.get("type") != 0:
            continue
        for linha in bloco.get("lines", []):
            for item in linha["spans"]:
                if not item["text"].strip():
                    continue
                if tuple(linha.get("dir", (1, 0))) != (1.0, 0.0):
                    raise ErroRelatorio("Texto girado: este arquivo não segue o modelo RMS enviado.")
                trechos.append(Trecho(
                    item["text"], item["origin"][0], item["origin"][1],
                    item["size"], item["font"], item["color"],
                ))
    resultado: list[Linha] = []
    for trecho in sorted(trechos, key=lambda t: (t.y, t.x)):
        if not resultado or abs(trecho.y - resultado[-1].y) > 0.35:
            resultado.append(Linha([trecho], trecho.y))
        else:
            resultado[-1].trechos.append(trecho)
    return resultado


def achar_rotulo(linha: Linha, x: float, tolerancia: float = 1.5):
    achados = [(t, CODIGO_NOME.fullmatch(t.texto.strip())) for t in linha.trechos
               if abs(t.x - x) <= tolerancia]
    return [(t, m) for t, m in achados if m is not None]


def montar_modelo(pagina, linhas: list[Linha], x_depto: float) -> Modelo:
    primeira = next(l for l in linhas if achar_rotulo(l, x_depto))
    legenda = next((l for l in linhas if l.y > primeira.y and
                    any(normalizar(t.texto.strip()) == "SECAO" for t in l.trechos)), None)
    if legenda is None:
        raise ErroRelatorio("Não encontrei o cabeçalho SEÇÃO abaixo de DEPARTAMENTO.")
    primeira_secao = next((l for l in linhas if l.y > legenda.y and any(
        CODIGO_NOME.fullmatch(t.texto.strip()) and x_depto + 4 < t.x < x_depto + 35
        for t in l.trechos)), None)
    if primeira_secao is None:
        raise ErroRelatorio("Não consegui reconhecer o primeiro código de seção.")
    legendas = [l for l in linhas if primeira.y < l.y < primeira_secao.y]
    if any(t.texto.strip().strip("-") and
           normalizar(t.texto.strip()) != "SECAO" for l in legendas for t in l.trechos):
        raise ErroRelatorio("O cabeçalho deste PDF difere do modelo RMS enviado.")
    campos_pagina = [(l, t) for l in linhas for t in l.trechos
                     if l.y < primeira.y and normalizar(t.texto).startswith("PAGINA")]
    if len(campos_pagina) != 1:
        raise ErroRelatorio("Não consegui reconhecer o campo de numeração das páginas.")
    contador_linha, contador_rotulo = campos_pagina[0]
    numeros = [t for t in contador_linha.trechos if t.x > contador_rotulo.x + 30]
    if not numeros:
        raise ErroRelatorio("O número de página não está no local esperado.")
    cabecalho = []
    for linha in linhas:
        if linha.y >= primeira.y:
            break
        itens = [t for t in linha.trechos if not
                 (abs(linha.y - contador_linha.y) < 0.5 and t in numeros)]
        if itens:
            cabecalho.append(Linha(itens, linha.y))
    return Modelo(
        pagina.rect.width, pagina.rect.height, cabecalho, legendas,
        primeira.y, primeira_secao.y, min(t.x for t in numeros),
        numeros[0].y, numeros[0].tamanho, numeros[0].fonte,
    )


def analisar(documento, progresso: Callable[[str], None], cancelar=None, tipo="magazan"):
    if tipo not in CONFIGURACOES:
        raise ErroRelatorio("Escolha Grupo Líder ou Supermercado.")
    permitidos = frozenset(CONFIGURACOES[tipo]["departamentos"])
    departamentos: dict[int, Departamento] = {}
    modelo = None
    passos = []
    for numero, pagina in enumerate(documento, 1):
        conferir_cancelamento(cancelar)
        if pagina.rotation or pagina.get_images() or pagina.get_drawings():
            raise ErroRelatorio(
                f"Página {numero}: contém imagens, gráficos ou rotação. "
                "Use o relatório RMS original com texto selecionável, no modelo enviado.")
        linhas = ler_linhas(pagina)
        if not linhas:
            raise ErroRelatorio(f"Página {numero}: não há texto selecionável. PDF escaneado não é aceito.")
        fontes = {t.fonte for l in linhas for t in l.trechos}
        desconhecidas = fontes.difference(FONTES)
        if desconhecidas:
            raise ErroRelatorio(f"Página {numero}: fonte não prevista: {', '.join(sorted(desconhecidas))}.")
        ancoras = [t for l in linhas for t in l.trechos
                   if normalizar(t.texto.strip()) == "DEPARTAMENTO"]
        if not ancoras:
            raise ErroRelatorio(f"Página {numero}: cabeçalho DEPARTAMENTO não encontrado.")
        x_depto = ancoras[0].x
        if any(abs(t.x - x_depto) > 1.5 for t in ancoras):
            raise ErroRelatorio(f"Página {numero}: cabeçalhos de departamento em colunas diferentes.")
        if modelo is None:
            modelo = montar_modelo(pagina, linhas, x_depto)
        if abs(pagina.rect.width - modelo.largura) > 1 or abs(pagina.rect.height - modelo.altura) > 1:
            raise ErroRelatorio("O PDF mistura tamanhos de página diferentes do modelo RMS.")
        # Exige o código alinhado ao título DEPARTAMENTO. Seção fica em outro recuo.
        atual = None
        secao_atual = None
        cabecalhos = []
        ultimo_y = None
        for linha in linhas:
            rotulos = achar_rotulo(linha, x_depto)
            if len(rotulos) > 1:
                raise ErroRelatorio(f"Página {numero}: mais de um departamento na mesma linha.")
            if rotulos:
                trecho, match = rotulos[0]
                codigo, nome = int(match[1]), match[2].strip()
                if linha.y < ancoras[0].y:
                    raise ErroRelatorio(f"Página {numero}: código acima do título DEPARTAMENTO.")
                if codigo in departamentos and departamentos[codigo].nome != nome:
                    raise ErroRelatorio(f"Departamento {codigo} aparece com nomes diferentes no PDF.")
                atual = departamentos.setdefault(codigo, Departamento(codigo, nome, linha))
                atual.paginas_origem.add(numero)
                secao_atual, cabecalhos, ultimo_y = None, [], None
                continue
            rotulos_secao = [(t, CODIGO_NOME.fullmatch(t.texto.strip())) for t in linha.trechos
                             if x_depto + 4 < t.x < x_depto + 35]
            rotulos_secao = [(t, m) for t, m in rotulos_secao if m]
            if rotulos_secao:
                if atual is None or len(rotulos_secao) != 1:
                    raise ErroRelatorio(f"Página {numero}: seção sem departamento reconhecido.")
                _, match = rotulos_secao[0]
                secao_atual = Secao(int(match[1]), match[2].strip(), linha)
                cabecalhos, ultimo_y = [], None
                continue
            if linha.dados():
                if atual is None or secao_atual is None:
                    raise ErroRelatorio(f"Página {numero}: produto sem departamento ou seção.")
                if not any(PRODUTO.match(t.texto.strip()) for t in linha.trechos):
                    raise ErroRelatorio(f"Página {numero}: linha de produto em formato diferente.")
                if not secao_atual.linhas:
                    if len(cabecalhos) != 2:
                        raise ErroRelatorio(f"Página {numero}: cabeçalho da tabela incompleto.")
                    secao_atual.cabecalhos = list(cabecalhos)
                    secao_atual.primeiro_y = linha.y
                if ultimo_y is not None and 6 <= linha.y - ultimo_y <= 10:
                    passos.append(linha.y - ultimo_y)
                ultimo_y = linha.y
                # Une a continuação da mesma seção nas páginas seguintes.
                if not secao_atual.linhas:
                    anterior = atual.secoes[-1] if atual.secoes else None
                    if anterior and (anterior.codigo, anterior.nome) == (secao_atual.codigo, secao_atual.nome):
                        secao_atual = anterior
                    else:
                        atual.secoes.append(secao_atual)
                secao_atual.linhas.append(linha)
                continue
            if any(PRODUTO.match(t.texto.strip()) for t in linha.trechos):
                raise ErroRelatorio(f"Página {numero}: produto sem EAN de 13 dígitos. Verifique o modelo.")
            textos = linha.textos()
            if secao_atual is not None and "EAN" in textos:
                cabecalhos = [linha]
            elif secao_atual is not None and cabecalhos and not cabecalhos[-1].dados() and all(
                    not t.strip("- ") for t in textos):
                if len(cabecalhos) == 1:
                    cabecalhos.append(linha)
        if atual is None:
            raise ErroRelatorio(f"Página {numero}: nenhum departamento reconhecido.")
        progresso(f"Leitura: página {numero} de {len(documento)}")
    if modelo is None:
        raise ErroRelatorio("O PDF não contém páginas.")
    if passos:
        modelo.passo = statistics.median(passos)
    escolhidos = {c: d for c, d in sorted(departamentos.items())
                  if c in permitidos and d.linhas()}
    if not escolhidos:
        raise ErroRelatorio(f"Nenhum departamento com produtos para {CONFIGURACOES[tipo]['titulo']} "
                            "foi encontrado neste PDF.")
    return modelo, escolhidos


def organizar(modelo: Modelo, depto: Departamento):
    paginas: list[list[tuple[Linha, float]]] = []
    limite = modelo.altura - 76  # Margem do relatório RMS, sem reduzir as letras.
    proximo_y = 0.0

    def nova_pagina(secao):
        pagina = [(l, l.y) for l in modelo.cabecalho]
        pagina.append((depto.rotulo, modelo.departamento_y))
        pagina.extend((l, l.y) for l in modelo.legenda_secao)
        paginas.append(pagina)
        return acrescentar_cabecalho(secao, modelo.secao_y)

    def acrescentar_cabecalho(secao, y):
        if secao.primeiro_y is None:
            raise ErroRelatorio("Seção sem posição inicial de produtos.")
        paginas[-1].append((secao.rotulo, y))
        for linha in secao.cabecalhos:
            paginas[-1].append((linha, y + linha.y - secao.rotulo.y))
        return y + secao.primeiro_y - secao.rotulo.y

    for secao in depto.secoes:
        delta = secao.primeiro_y - secao.rotulo.y
        if not paginas or proximo_y + delta > limite:
            proximo_y = nova_pagina(secao)
        else:
            proximo_y = acrescentar_cabecalho(secao, proximo_y)
        for linha in secao.linhas:
            if proximo_y > limite + 0.01:
                proximo_y = nova_pagina(secao)
            if proximo_y > limite:
                raise ErroRelatorio("Cabeçalho muito alto para caber na página.")
            paginas[-1].append((linha, proximo_y))
            proximo_y += modelo.passo
    return paginas


def desenhar(pagina, linha: Linha, y: float):
    for t in linha.trechos:
        cor = (((t.cor >> 16) & 255) / 255, ((t.cor >> 8) & 255) / 255, (t.cor & 255) / 255)
        pagina.insert_text((t.x, y + t.y - linha.y), t.texto,
                           fontsize=t.tamanho, fontname=FONTES[t.fonte], color=cor)


def gravar_pdf(destino: Path, modelo: Modelo, depto: Departamento, cancelar=None) -> int:
    planos = organizar(modelo, depto)
    with fitz.open() as saida:
        for numero, plano in enumerate(planos, 1):
            conferir_cancelamento(cancelar)
            pagina = saida.new_page(width=modelo.largura, height=modelo.altura)
            desenho = pagina.new_shape()
            for linha, y in plano:
                desenhar(desenho, linha, y)
            desenho.insert_text((modelo.contador_x, modelo.contador_y),
                                f"{numero:>2} / {len(planos)}", fontsize=modelo.contador_tamanho,
                                fontname=FONTES[modelo.contador_fonte])
            desenho.commit()
        saida.set_metadata({"title": f"{depto.codigo} - {depto.nome}",
                            "creator": "Separador de departamentos RMS",
                            "subject": "Relatório separado por departamento"})
        saida.save(str(destino), garbage=4, deflate=True)
    # O resultado só é publicado quando todos os campos batem com a origem.
    esperado = [l.assinatura() for l in depto.linhas()]
    with fitz.open(destino) as revisao:
        obtido = [l.assinatura() for p in revisao for l in ler_linhas(p) if l.dados()]
        if obtido != esperado:
            raise ErroRelatorio(f"A conferência de produtos e valores falhou em {depto.codigo}. "
                                "Nenhum resultado parcial foi publicado.")
        for pagina in revisao:
            x = next(t.x for l in ler_linhas(pagina) for t in l.trechos
                     if normalizar(t.texto.strip()) == "DEPARTAMENTO")
            codigos = [int(m[1]) for l in ler_linhas(pagina) for _, m in achar_rotulo(l, x)]
            if codigos != [depto.codigo]:
                raise ErroRelatorio(f"Falha na conferência do cabeçalho do departamento {depto.codigo}.")
    return len(planos)


def contar_paginas_para_capa(pasta: Path, resumo: list[dict]):
    """Conta os PDFs já gravados; a linha especial pertence a 212 / seção 266."""
    contagens = {}
    paginas_266 = set()
    for registro in resumo:
        codigo = registro["codigo"]
        with fitz.open(pasta / registro["arquivo"]) as pdf:
            contagens[codigo] = len(pdf)
            if len(pdf) != registro["paginas"]:
                raise ErroRelatorio(f"O número de páginas do PDF {codigo} mudou antes da geração da capa.")
            if codigo != 212:
                continue
            for numero, pagina in enumerate(pdf, 1):
                linhas = ler_linhas(pagina)
                ancora = next(t for l in linhas for t in l.trechos
                              if normalizar(t.texto.strip()) == "DEPARTAMENTO")
                secao = None
                for linha in linhas:
                    if achar_rotulo(linha, ancora.x):
                        secao = None
                        continue
                    secoes = [CODIGO_NOME.fullmatch(t.texto.strip()) for t in linha.trechos
                              if ancora.x + 4 < t.x < ancora.x + 35]
                    secoes = [m for m in secoes if m is not None]
                    if secoes:
                        secao = int(secoes[0][1])
                    elif linha.dados() and secao == 266:
                        paginas_266.add(numero)
    return contagens, len(paginas_266)


def separar(arquivo: Path, pasta_base: Path, progresso: Callable[[str], None] = print,
            cancelar: threading.Event | None = None, tipo: str = "magazan",
            modelo_capa: Path | str | None = "auto") -> dict:
    if tipo not in CONFIGURACOES:
        raise ErroRelatorio("Escolha Grupo Líder ou Supermercado.")
    configuracao = CONFIGURACOES[tipo]
    if tipo == "magazan" and modelo_capa is not None:
        modelo_capa = (Path(__file__).resolve().parent.parent / "assets" / "CAPA_DE_ALTERACAO.ods"
                       if modelo_capa == "auto" else Path(modelo_capa).expanduser().resolve())
        if not modelo_capa.is_file():
            raise ErroRelatorio("Modelo da capa não encontrado. Extraia todos os arquivos do ZIP ou selecione o modelo .ods.")
    if fitz is None:
        raise ErroRelatorio("Dependência ausente. Abra INICIAR.bat para instalar o PyMuPDF.")
    fitz.TOOLS.set_small_glyph_heights(True)
    arquivo, pasta_base = Path(arquivo).expanduser().resolve(), Path(pasta_base).expanduser().resolve()
    if not arquivo.is_file() or arquivo.suffix.lower() != ".pdf":
        raise ErroRelatorio("Selecione um arquivo PDF existente.")
    conferir_cancelamento(cancelar)
    # Lê exclusivamente o PDF selecionado, sem procurar em outras pastas.
    with fitz.open(stream=arquivo.read_bytes(), filetype="pdf") as documento:
        if documento.needs_pass:
            raise ErroRelatorio("O PDF exige senha. Use uma cópia desbloqueada por você.")
        total_origem = len(documento)
        modelo, departamentos = analisar(documento, progresso, cancelar, tipo=tipo)
    pasta_base.mkdir(parents=True, exist_ok=True)
    nome = f"{configuracao['pasta']}_{nome_seguro(arquivo.stem)[:60]}_{datetime.now():%Y-%m-%d_%H-%M-%S}"
    destino = pasta_base / nome
    sequencia = 2
    while destino.exists():
        destino = pasta_base / f"{nome}_{sequencia}"
        sequencia += 1
    temporaria = Path(tempfile.mkdtemp(prefix=".separando_pdf_", dir=str(pasta_base)))
    resumo = []
    capa = None
    try:
        for codigo, depto in departamentos.items():
            conferir_cancelamento(cancelar)
            nome_pdf = f"{codigo} - {nome_seguro(depto.nome)}.pdf"
            progresso(f"Gerando {codigo} - {depto.nome} ({len(depto.linhas())} produtos)...")
            paginas = gravar_pdf(temporaria / nome_pdf, modelo, depto, cancelar)
            resumo.append({"codigo": codigo, "departamento": depto.nome, "arquivo": nome_pdf,
                           "produtos": len(depto.linhas()), "paginas": paginas,
                           "paginas_origem": ", ".join(map(str, sorted(depto.paginas_origem)))})
        if tipo == "magazan" and modelo_capa is not None:
            conferir_cancelamento(cancelar)
            progresso("Conferindo as páginas dos PDFs finais e preenchendo a coluna C da capa...")
            contagens, paginas_266 = contar_paginas_para_capa(temporaria, resumo)
            capa = atualizar_capa(modelo_capa, temporaria / "CAPA_DE_ALTERACAO_PREENCHIDA.ods", contagens, paginas_266)
        ausentes = sorted(set(configuracao["departamentos"]) - departamentos.keys())
        with (temporaria / "RESUMO.csv").open("w", encoding="utf-8-sig", newline="") as f:
            escritor = csv.writer(f, delimiter=";")
            escritor.writerow(["Código", "Departamento", "PDF", "Produtos", "Páginas geradas", "Páginas de origem"])
            for r in resumo:
                escritor.writerow([r["codigo"], r["departamento"], r["arquivo"], r["produtos"],
                                    r["paginas"], r["paginas_origem"]])
        texto = [configuracao["titulo"].upper(), configuracao["descricao"], "",
                 f"PDF de origem: {arquivo.name}", f"Páginas lidas: {total_origem}",
                 f"PDFs gerados: {len(resumo)}", f"Produtos conferidos: {sum(r['produtos'] for r in resumo)}",
                 "", "Arquivos:"]
        texto.extend(f"{r['arquivo']} | {r['produtos']} produtos | {r['paginas']} página(s)" for r in resumo)
        texto += ["", "Códigos sem produtos neste PDF: " + (", ".join(map(str, ausentes)) or "nenhum"),
                  "", "O PDF original foi apenas lido. Nenhuma informação de preço foi recalculada.",
                  "Cada linha de produto foi conferida com a origem antes da conclusão.",
                  "A numeração das páginas foi refeita para cada departamento."]
        if capa:
            texto += ["", "Capa preenchida: " + capa["arquivo"],
                      "Coluna C atualizada nas abas: " + ", ".join(capa["abas"]),
                      "Sem páginas: campo vazio na coluna C. Páginas impressas (D): preenchimento manual.",
                      "Linha 215-/266: seção 266 do departamento 212 = "
                      + (str(capa["paginas_212_266"]) + " página(s)." if capa["paginas_212_266"]
                         else "sem páginas (campo vazio)."),
                      "As demais colunas, os estilos e as fórmulas da capa foram preservados."]
        (temporaria / "RESUMO.txt").write_text("\n".join(texto) + "\n", encoding="utf-8-sig")
        conferir_cancelamento(cancelar)
        temporaria.rename(destino)
    except BaseException:
        shutil.rmtree(temporaria, ignore_errors=True)
        raise
    progresso(f"Concluído: {len(resumo)} PDFs e {sum(r['produtos'] for r in resumo)} produtos conferidos.")
    return {"pasta": str(destino), "arquivos": resumo, "ausentes": ausentes, "tipo": tipo,
            "capa": capa,
            "departamentos_permitidos": list(configuracao["departamentos"]),
            "produtos": sum(r["produtos"] for r in resumo), "paginas_origem": total_origem}


def interface(tipo_inicial="magazan", modelo_capa_inicial="auto"):
    import interface_grafica

    if fitz is None:
        raise ErroRelatorio("Dependência ausente. Abra INICIAR.bat para preparar o aplicativo.")
    interface_grafica.abrir(sys.modules[__name__], tipo_inicial, modelo_capa_inicial)


def avisar_falha(mensagem: str) -> None:
    """A janela abre sem console; uma falha ao iniciar precisa aparecer na tela."""
    try:
        from tkinter import messagebox
        messagebox.showerror("Alterados PDF", mensagem)
    except Exception:
        print("ERRO:", mensagem, file=sys.stderr)


def main() -> int:
    parser = argparse.ArgumentParser(description="Separa o relatório RMS em Alterados Grupo Líder ou Alterados Supermercado.")
    parser.add_argument("pdf", nargs="?", type=Path, help="PDF geral; sem este argumento, abre a janela")
    parser.add_argument("--saida", type=Path, help="Pasta base para salvar a nova pasta de departamentos")
    parser.add_argument("--tipo", choices=tuple(CONFIGURACOES), default="magazan",
                        help="magazan: 201 a 228; supermercado: 100, 102, 103, 104, 110, 300 e 500")
    grupo_capa = parser.add_mutually_exclusive_group()
    grupo_capa.add_argument("--capa", type=Path, help="Modelo .ods da capa do Grupo Líder; por padrão, usa o modelo do pacote")
    grupo_capa.add_argument("--sem-capa", action="store_true", help="Gera somente os PDFs, sem preencher capa")
    args = parser.parse_args()
    try:
        if args.pdf is None:
            if args.saida is not None:
                parser.error("--saida precisa ser acompanhado do caminho do PDF")
            try:
                interface(args.tipo, None if args.sem_capa else args.capa or "auto")
            except Exception as erro:
                avisar_falha(str(erro))
                return 1
        else:
            r = separar(args.pdf, args.saida or args.pdf.resolve().parent / "PDFs_por_departamento", tipo=args.tipo,
                        modelo_capa=None if args.sem_capa else args.capa or "auto")
            print("Pasta:", r["pasta"])
            print("Códigos sem produtos:", ", ".join(map(str, r["ausentes"])) or "nenhum")
        return 0
    except (ErroRelatorio, OSError, ValueError, Cancelado) as erro:
        print("ERRO:", erro, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Operação interrompida.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
