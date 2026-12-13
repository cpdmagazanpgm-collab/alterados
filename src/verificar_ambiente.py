#!/usr/bin/env python3
"""Verifica dependências, as duas abas e o PDF, sem usar relatórios do usuário."""
from __future__ import annotations

import argparse
import importlib.util
import struct
import sys
from importlib.metadata import version
from pathlib import Path

VERSAO_PDF = "1.26.6"


def verificar(rapido=False, sem_interface=False):
    if not (3, 10) <= sys.version_info[:2] < (3, 15):
        raise RuntimeError("Use Python 3.10 a 3.14. O instalador pode preparar o Python 3.13.")
    if struct.calcsize("P") != 8:
        raise RuntimeError("Use o Python de 64 bits para este pacote.")
    import ssl
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    import pymupdf

    instalada = version("PyMuPDF")
    if instalada != VERSAO_PDF:
        raise RuntimeError(f"PyMuPDF {instalada}: apague a pasta .venv e abra INICIAR.bat para instalar {VERSAO_PDF}.")
    caminho = Path(__file__).resolve().with_name("separar_departamentos.py")
    if not caminho.is_file():
        raise RuntimeError("separar_departamentos.py não encontrado. Extraia o ZIP completo.")
    spec = importlib.util.spec_from_file_location("separador_verificacao", caminho)
    if spec is None or spec.loader is None:
        raise RuntimeError("Não foi possível carregar o aplicativo.")
    app = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = app
    diretorio = str(caminho.parent)
    sys.path.insert(0, diretorio)
    try:
        spec.loader.exec_module(app)
        importlib.import_module("interface_grafica")
        if app.fitz is None or not callable(app.separar):
            raise RuntimeError("O aplicativo não conseguiu carregar o componente de PDF.")
        if tuple(app.CONFIGURACOES) != ("magazan", "supermercado"):
            raise RuntimeError("As configurações das duas abas não foram encontradas.")
        if tuple(app.DEPARTAMENTOS_SUPERMERCADO) != (100, 102, 103, 104, 110, 300, 500):
            raise RuntimeError("A lista de departamentos de supermercado foi alterada.")
        if tuple(app.DEPARTAMENTOS_MAGAZAN) != tuple(range(201, 229)):
            raise RuntimeError("A faixa de departamentos do Grupo Líder foi alterada.")
        modelo_capa = caminho.parent.parent / "assets" / "CAPA_DE_ALTERACAO.ods"
        if not callable(app.atualizar_capa) or not modelo_capa.is_file():
            raise RuntimeError("O modelo ou o componente de preenchimento da capa não foi encontrado.")
    finally:
        sys.modules.pop(spec.name, None)
        sys.path.remove(diretorio)
    if not rapido:
        if not sem_interface:
            raiz = tk.Tk()
            raiz.withdraw()
            try:
                ttk.Style(raiz).theme_use("clam")
                abas = ttk.Notebook(raiz)
                for titulo in ("Alterados Grupo Líder", "Alterados Supermercado"):
                    abas.add(ttk.Frame(abas), text=titulo)
                if len(abas.tabs()) != 2:
                    raise RuntimeError("Não foi possível criar as duas abas.")
                raiz.update_idletasks()
            finally:
                raiz.destroy()
        with pymupdf.open() as doc:
            pagina = doc.new_page(width=792, height=612)
            pagina.insert_text((20, 30), "TESTE PDF 0000000012345 123,45", fontname="cobo", fontsize=6)
            conteudo = doc.tobytes(garbage=4, deflate=True)
        with pymupdf.open(stream=conteudo, filetype="pdf") as doc:
            if "0000000012345 123,45" not in doc[0].get_text():
                raise RuntimeError("O teste de escrita e leitura de PDF falhou.")
            doc[0].get_pixmap(matrix=pymupdf.Matrix(1, 1))
    print(f"OK: Python {sys.version_info.major}.{sys.version_info.minor}, Tkinter, duas abas e PyMuPDF {instalada}.")


def main():
    parser = argparse.ArgumentParser(description="Verifica o ambiente do separador.")
    parser.add_argument("--rapido", action="store_true", help="Verificação de inicialização sem janela")
    parser.add_argument("--sem-interface", action="store_true", help="Teste sem display para manutenção")
    args = parser.parse_args()
    try:
        verificar(args.rapido, args.sem_interface)
        return 0
    except Exception as erro:
        print(f"ERRO: {erro}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
