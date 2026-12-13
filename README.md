# Alterados PDF

Aplicativo para separar relatórios de alterações de preços em PDFs por
departamento e, opcionalmente, preencher a capa ODS do Grupo Líder.

## Requisitos

- Windows 10 ou 11, 64 bits.
- Python 3.10 a 3.14, 64 bits. O instalador tenta preparar o Python 3.13
  automaticamente se não encontrar uma versão compatível.
- Acesso à internet durante a instalação das dependências.

## Instalação e uso

1. Extraia todos os arquivos do projeto para uma pasta.
2. Execute `INICIAR.bat`. Na primeira vez ele instala o que falta e cria o
   atalho "Alterados PDF" na área de trabalho; depois, é só abrir o atalho.
3. Escolha o PDF geral, selecione a aba Grupo Líder ou Supermercado e informe a
   pasta de destino.
4. Na aba Grupo Líder, mantenha o preenchimento da capa ativado se quiser gerar
   também uma cópia preenchida do modelo ODS.

O instalador cria o ambiente virtual local `.venv`. Não é necessário ativá-lo
manualmente. O `INICIAR.bat` verifica o ambiente em toda abertura e repete a
instalação quando necessário. Se o ambiente estiver incompatível, ele será
removido e recriado; pastas `.venv_anterior_*` não são criadas.

Para executar pelo terminal, passe os argumentos ao BAT, por exemplo:

```bat
INICIAR.bat "C:\Relatorios\geral.pdf" --tipo supermercado
```

Consulte [docs/LEIA_ME.txt](docs/LEIA_ME.txt) para detalhes sobre as abas,
departamentos aceitos, capa, formato dos PDFs e opções de terminal.

## Estrutura do projeto

```text
.
├── assets/
│   ├── CAPA_DE_ALTERACAO.ods
│   ├── icone.ico
│   └── icone.png
├── docs/
│   ├── LEIA_ME.txt
│   └── instalacao-manual-antiga.txt
├── src/
│   ├── capa_ods.py
│   ├── instalar_dependencias.ps1
│   ├── interface_grafica.py
│   ├── separar_departamentos.py
│   └── verificar_ambiente.py
├── .gitignore
├── INICIAR.bat
├── README.md
└── requirements.txt
```

Os resultados são salvos na pasta de destino escolhida. O log da instalação
fica em `logs/instalacao.log`; essa pasta é criada automaticamente e não é
versionada. O ambiente `.venv` e os caches Python também ficam fora do Git.

## Desenvolvimento e verificação

As dependências Python estão listadas em `requirements.txt`. Para verificar o
ambiente e executar os testes internos do aplicativo após a instalação:

```bat
.venv\Scripts\python.exe -I src\verificar_ambiente.py
```

O verificador confere a versão do Python, Tkinter, PyMuPDF, as duas abas e a
leitura e renderização de um PDF de teste.
