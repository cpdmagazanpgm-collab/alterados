"""Preenche a coluna C da capa ODS e deixa D livre para preenchimento manual.

Usa apenas a biblioteca padrão do Python. Não exige Excel ou LibreOffice.
Sem páginas, C fica vazia. Mantém as três capas, estilos e demais colunas.
"""
from __future__ import annotations

import os
import re
import unicodedata
from copy import copy
from pathlib import Path
from xml.dom import Node, minidom
from zipfile import ZipFile

TABLE = "urn:oasis:names:tc:opendocument:xmlns:table:1.0"
TEXT = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
OFFICE = "urn:oasis:names:tc:opendocument:xmlns:office:1.0"
CALCEXT = "urn:org:documentfoundation:names:experimental:calc:xmlns:calcext:1.0"
CELULAS = {"table-cell", "covered-table-cell"}
ESPECIAL_266 = re.compile(r"^\s*215\s*-\s*/\s*266(?:\D|$)")
DEPARTAMENTO = re.compile(r"^\s*(\d{3})\s*-")


def _normalizar(texto):
    texto = unicodedata.normalize("NFD", texto)
    return " ".join("".join(c for c in texto if not unicodedata.combining(c)).split()).upper()


def _texto_no(no):
    if no.nodeType in (Node.TEXT_NODE, Node.CDATA_SECTION_NODE):
        return no.data
    return "".join(_texto_no(filho) for filho in no.childNodes)


def _texto_celula(celula):
    return " ".join(_texto_no(no) for no in celula.childNodes
                    if no.nodeType == Node.ELEMENT_NODE and no.namespaceURI == TEXT and no.localName == "p")


def _celula(linha, coluna, separar=False):
    inicio = 1
    for celula in list(linha.childNodes):
        if celula.nodeType != Node.ELEMENT_NODE or celula.namespaceURI != TABLE or celula.localName not in CELULAS:
            continue
        repeticoes = int(celula.getAttributeNS(TABLE, "number-columns-repeated") or "1")
        if inicio <= coluna < inicio + repeticoes:
            if celula.localName == "covered-table-cell" and separar:
                raise ValueError(f"A coluna {chr(64 + coluna)} contém uma célula mesclada incompatível com o modelo.")
            if not separar or repeticoes == 1:
                return celula
            # As colunas podem ser a MESMA célula repetida no XML. Isola apenas
            # a coluna pedida, mantendo as outras repetições intactas.
            antes, depois = coluna - inicio, inicio + repeticoes - coluna - 1
            escolhido = None
            for quantidade, alvo in ((antes, False), (1, True), (depois, False)):
                if not quantidade:
                    continue
                clone = celula.cloneNode(deep=True)
                if clone.hasAttributeNS(TABLE, "number-columns-repeated"):
                    clone.removeAttributeNS(TABLE, "number-columns-repeated")
                if quantidade > 1:
                    clone.setAttributeNS(TABLE, "table:number-columns-repeated", str(quantidade))
                linha.insertBefore(clone, celula)
                if alvo:
                    escolhido = clone
            linha.removeChild(celula)
            return escolhido
        inicio += repeticoes
    raise ValueError(f"Coluna {coluna} não encontrada em uma linha da capa.")


def _linhas(folha):
    numero = 1
    for linha in folha.getElementsByTagNameNS(TABLE, "table-row"):
        # Não visita uma eventual tabela aninhada dentro de uma célula.
        pai = linha.parentNode
        while pai is not None and not (pai.namespaceURI == TABLE and pai.localName == "table"):
            pai = pai.parentNode
        if pai is not folha:
            continue
        repeticoes = int(linha.getAttributeNS(TABLE, "number-rows-repeated") or "1")
        yield numero, linha, repeticoes
        numero += repeticoes


def _preencher(celula, valor):
    """Grava um número positivo ou uma célula realmente vazia (None)."""
    tem_tipo_calcext = celula.hasAttributeNS(CALCEXT, "value-type")
    for atributo in list(celula.attributes.values()):
        if atributo.namespaceURI == OFFICE and atributo.localName in {
            "value", "value-type", "string-value", "date-value", "time-value", "boolean-value", "currency"
        }:
            celula.removeAttributeNS(OFFICE, atributo.localName)
    if celula.hasAttributeNS(TABLE, "formula"):
        celula.removeAttributeNS(TABLE, "formula")
    if tem_tipo_calcext:
        celula.removeAttributeNS(CALCEXT, "value-type")
    if valor is not None:
        celula.setAttributeNS(OFFICE, "office:value-type", "float")
        celula.setAttributeNS(OFFICE, "office:value", str(valor))
        if tem_tipo_calcext:
            celula.setAttributeNS(CALCEXT, "calcext:value-type", "float")
    paragrafos = [no for no in celula.childNodes if no.nodeType == Node.ELEMENT_NODE
                  and no.namespaceURI == TEXT and no.localName == "p"]
    paragrafo = paragrafos[0].cloneNode(deep=False) if paragrafos else celula.ownerDocument.createElementNS(TEXT, "text:p")
    if valor is not None:
        paragrafo.appendChild(celula.ownerDocument.createTextNode(str(valor)))
    for no in paragrafos:
        celula.removeChild(no)
    celula.appendChild(paragrafo)


def atualizar_capa(modelo: Path, destino: Path, contagens: dict[int, int], paginas_212_266: int):
    modelo, destino = Path(modelo), Path(destino)
    if not modelo.is_file() or modelo.suffix.lower() != ".ods":
        raise ValueError("Selecione o modelo CAPA DE ALTERAÇÃO em formato .ods.")
    if modelo.resolve() == destino.resolve():
        raise ValueError("A capa preenchida precisa ser salva como cópia do modelo.")
    if any(type(codigo) is not int or not 201 <= codigo <= 228 or type(paginas) is not int or paginas <= 0
           for codigo, paginas in contagens.items()):
        raise ValueError("Contagens de páginas inválidas para a capa do Grupo Líder.")
    if type(paginas_212_266) is not int or not 0 <= paginas_212_266 <= contagens.get(212, 0):
        raise ValueError("Contagem inválida da seção 266 dentro do departamento 212.")

    with ZipFile(modelo) as origem:
        if origem.testzip() is not None:
            raise ValueError("O modelo ODS está corrompido.")
        nomes = origem.namelist()
        if len(set(nomes)) != len(nomes) or "content.xml" not in nomes:
            raise ValueError("O modelo não é um arquivo ODS válido.")
        if any("signatures" in nome.lower() for nome in nomes):
            raise ValueError("Use uma cópia não assinada do modelo da capa.")
        if origem.getinfo("content.xml").file_size > 20_000_000:
            raise ValueError("O modelo da capa excede o tamanho suportado.")
        original_xml = origem.read("content.xml")
        if b"<!DOCTYPE" in original_xml.upper():
            raise ValueError("Este modelo ODS contém uma declaração XML não suportada.")
        doc = minidom.parseString(original_xml)
        alteracoes = []
        folhas_atualizadas = []
        for folha in doc.getElementsByTagNameNS(TABLE, "table"):
            linhas = list(_linhas(folha))
            if not linhas:
                continue
            if _normalizar(_texto_celula(_celula(linhas[0][1], 1))) != "CAPA DE ALTERACAO":
                continue
            cabecalho = next((linha for n, linha, _ in linhas if n == 3), None)
            if cabecalho is None or "PAGINAS" not in _normalizar(_texto_celula(_celula(cabecalho, 3))):
                raise ValueError("O cabeçalho Nº de páginas não foi encontrado na coluna C da capa.")
            if "PAGINAS IMPRESSAS" not in _normalizar(_texto_celula(_celula(cabecalho, 4))):
                raise ValueError("O cabeçalho Páginas impressas não foi encontrado na coluna D da capa.")
            nome = folha.getAttributeNS(TABLE, "name")
            encontrados = set()
            especial_encontrado = False
            for numero, linha, repeticoes in linhas:
                rotulo = _texto_celula(_celula(linha, 1)).strip()
                if ESPECIAL_266.match(rotulo):
                    if especial_encontrado:
                        raise ValueError(f"A linha 215-/266 está duplicada na aba {nome}.")
                    especial_encontrado = True
                    valor = paginas_212_266  # Regra confirmada: seção 266 do DEPTO 212.
                else:
                    match = DEPARTAMENTO.match(rotulo)
                    if not match or not 201 <= int(match[1]) <= 228:
                        continue
                    codigo = int(match[1])
                    if codigo in encontrados:
                        raise ValueError(f"O departamento {codigo} está duplicado na aba {nome}.")
                    encontrados.add(codigo)
                    valor = contagens.get(codigo, 0)
                if repeticoes != 1:
                    raise ValueError(f"A linha {numero} da capa está repetida e não pode ser preenchida com segurança.")
                # Zero não é escrito nem fica oculto no arquivo: C fica vazia.
                # D começa vazia em cada nova capa e será preenchida à mão.
                for coluna, quantidade in ((3, valor if valor > 0 else None), (4, None)):
                    celula = _celula(linha, coluna, separar=True)
                    estilo = celula.getAttributeNS(TABLE, "style-name")
                    _preencher(celula, quantidade)
                    alteracoes.append((nome, numero, coluna, quantidade, estilo))
            faltam = set(contagens).difference(encontrados)
            if faltam:
                raise ValueError(f"A capa {nome} não possui linha para os departamentos gerados: "
                                 + ", ".join(map(str, sorted(faltam))) + ". Atualize o modelo da capa.")
            if not especial_encontrado:
                raise ValueError(f"A linha 215-/266 não foi encontrada na aba {nome}.")
            folhas_atualizadas.append(nome)
        if not folhas_atualizadas or not alteracoes:
            raise ValueError("Nenhuma aba CAPA DE ALTERAÇÃO compatível foi encontrada no modelo.")
        novo_xml = doc.toxml(encoding="UTF-8")
        doc.unlink()
        destino.parent.mkdir(parents=True, exist_ok=True)
        temporario = destino.with_name("." + destino.name + ".tmp")
        try:
            with ZipFile(temporario, "w") as resultado:
                resultado.comment = origem.comment
                for info in origem.infolist():
                    resultado.writestr(copy(info), novo_xml if info.filename == "content.xml" else origem.read(info.filename))
            with ZipFile(temporario) as conferir:
                if conferir.testzip() is not None:
                    raise ValueError("A validação da capa ODS preenchida falhou.")
                if conferir.namelist() != nomes or any(conferir.read(nome) != origem.read(nome)
                                                       for nome in nomes if nome != "content.xml"):
                    raise ValueError("A validação de preservação do modelo da capa falhou.")
                revisao = minidom.parseString(conferir.read("content.xml"))
                tabelas = {s.getAttributeNS(TABLE, "name"): s for s in revisao.getElementsByTagNameNS(TABLE, "table")}
                for nome, numero, coluna, valor, estilo in alteracoes:
                    linha = next(l for n, l, _ in _linhas(tabelas[nome]) if n == numero)
                    celula = _celula(linha, coluna)
                    esperado = "" if valor is None else str(valor)
                    vazio_valido = (valor is not None or not any(
                        celula.hasAttributeNS(namespace, atributo)
                        for namespace, atributo in ((OFFICE, "value-type"), (OFFICE, "value"),
                                                    (CALCEXT, "value-type"), (TABLE, "formula"))))
                    if (celula.getAttributeNS(OFFICE, "value") != esperado
                            or _texto_celula(celula) != esperado or not vazio_valido
                            or celula.getAttributeNS(TABLE, "style-name") != estilo):
                        raise ValueError(f"A conferência da célula {chr(64 + coluna)}{numero} na aba {nome} falhou.")
                revisao.unlink()
            os.replace(temporario, destino)
        finally:
            temporario.unlink(missing_ok=True)
    return {"arquivo": destino.name, "abas": folhas_atualizadas, "celulas": len(alteracoes),
            "paginas_212_266": paginas_212_266, "contagens": dict(contagens)}
