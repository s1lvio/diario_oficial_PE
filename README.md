# Automação de Consulta ao Diário Oficial de Pernambuco (DOE-PE) com Hermes Agent

Pipeline automatizado desenvolvido para coletar, processar e pesquisar portarias específicas na edição diária do **Diário Oficial de Pernambuco** (publicado pela CEPE Editora), utilizando agentes autônomos e processamento local de PDFs.

## Visão Geral da Arquitetura

O projeto combina a capacidade de raciocínio e geração de código do **Hermes Agent** — impulsionado pelo modelo **NVIDIA Nemotron-3.5-Super-v1-120B** — com scripts em Shell e Python para realizar o download e a mineração de texto dos cadernos oficiais.

```mermaid
flowchart TD
    A[Hermes Agent / Nemotron-3.5-Super-v1-120B] -->|Orquestra execução| B(envia_portaria.sh)
    B -->|Dispara coleta| C[portarias.py]
    C -->|GET Direto| D[(Servidor AWS / CEPE)]
    D -->|Retorna PDF do Dia| C
    C -->|Extrai texto via pdfplumber| E[Base Textual Extraída]
    E -->|Busca termo/portaria| F[Resultado da Pesquisa]
```

## Tecnologias e Dependências

* **Orquestração e IA:** Hermes Agent + `nvidia/nemotron-3.5-super-v1-120b`
* **Automação de Sistema:** Shell Script (Bash)
* **Linguagem Base:** Python 3
* **Bibliotecas Python:**
  * `requests` & `urllib3`: Requisições HTTP e gerenciamento de conexões.
  * `beautifulsoup4`: Parsing de estrutura HTML (utilizado na etapa inicial de mapeamento).
  * `pdfplumber`: Extração precisa de texto e tabelas a partir dos arquivos PDF.

## Desafios Técnicos e Soluções (Troubleshooting)

Durante o desenvolvimento e a execução assistida pelos agentes (com prototipação inicial via ChatGPT e refatoração autônoma pelo Hermes), enfrentamos um bloqueio crítico na coleta:

1. **O Problema (Endpoint `null`):**
   A abordagem inicial utilizava uma requisição HTTP `GET` diretamente na página/endpoint padrão de consulta da CEPE Editora. No entanto, o servidor retornava resposta vazia (`null`), impedindo a captura do binário do PDF.
2. **A Solução (Rota Direta AWS):**
   Através da inspeção da página e do tráfego de rede, identificou-se que os arquivos PDF das edições são servidos diretamente a partir de um bucket/servidor na **AWS**. 
3. **Refatoração Autônoma:**
   Com o padrão de URL direta da AWS mapeado, o Hermes Agent reescreveu os scripts de coleta apontando diretamente para o repositório de armazenamento, viabilizando o download íntegro do Diário Oficial de Pernambuco do dia e a subsequente varredura das portarias pelo `pdfplumber`.

## Estrutura do Projeto

```text
├── envia_portaria.sh       # Script shell para inicialização e controle de fluxo
├── portarias.py            # Script Python para download (AWS) e extração (pdfplumber)
├── downloads/              # Diretório temporário para os PDFs baixados
├── requirements.txt        # Dependências do projeto
└── README.md
```

## Como Executar

### 1. Clonar o repositório
```bash
git clone https://github.com/seu-usuario/seu-repositorio.git
cd seu-repositorio
```

### 2. Configurar o ambiente virtual e instalar dependências
```bash
python3 -m venv venv
source venv/bin/activate
pip3 install requests beautifulsoup4 urllib3 pdfplumber
```

### 3. Executar a automação
```bash
chmod +x envia_portaria.sh
./envia_portaria.sh
```
