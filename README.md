# Delivery Data Lake Agent

Ask a question about delivery data in plain English. A router passes it to one of three agents, which writes the SQL, looks after the files in the data lake, or searches the web.

![A question, the answer table and the steps behind it](images/question.png)

## How it works

```mermaid
flowchart LR
    U([You]) --> R{Router}
    R --> D[Data lake developer]
    R --> I[Insights analyst]
    R --> W[Web researcher]

    D <-->|loops until done| S[(S3 buckets<br>create, list, save, delete)]
    D -.->|every delete| H{{You approve or refuse}}

    I --> E[Read tables and<br>data dictionary] --> C[Write SQL] --> K{Safe?}
    K -->|yes| X[Run it and explain]
    K -->|no| N[Stop]
    X -.->|failed: one more try| C

    W <-->|loops until done| G[Web search]
```

| Agent | File | What it does |
|---|---|---|
| Router | `agent/router.py` | Reads each message and picks one agent |
| Data lake developer | `agent/datalake_dev.py` | Creates buckets, and lists, saves, reads and deletes files |
| Insights analyst | `agent/insights_analyst.py` | Turns a question into SQL, checks it, runs it and explains the result |
| Web researcher | `agent/web_researcher.py` | Searches the web and answers with links |

Built with Python, LangGraph, Amazon S3 (through boto3), DuckDB, Parquet and Streamlit.

## What stops it going wrong

An AI model can make mistakes, so the important rules are ordinary code that it can't talk its way past.

- **Deleting needs a person.** The agent stops and waits for you to approve or refuse.
- **The source tables can't be changed,** even if you approve it.
- **SQL is checked before it runs.** Only a single SELECT on the four known tables is allowed. The database is also locked, so a query can't open files or reach the internet.
- **Made-up numbers are flagged.** Every number in a written answer is compared with the query result. If one isn't there, the answer says so.
- **The web researcher has no lake tools,** so a web page can't trick it into deleting data.
- **Loops have a limit,** so an agent can't run forever.

![The agent waiting for approval before deleting a file](images/approval.png)

## Run it

You need Python 3.11 or newer.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

It starts in **demo mode**, which needs no key and costs nothing. Demo mode is not AI. It follows fixed rules and only knows the example questions, so you can see how the parts fit together.

To ask anything you like, copy `.env.example` to `.env` and add a model. It works with Google Gemini, OpenAI, Anthropic, or a model on your own computer through Ollama.

The data lake is a practice S3 server that runs on your computer and is wiped when the app stops. Set `LAKE_MODE=aws` to use a real S3 account.

## Test it and score it

```bash
python -m pytest           # 50 tests of the code, no AI needed
python -m evals.run_evals  # scores the AI model you chose
```

The tests use a scripted model that misbehaves on purpose: it writes broken SQL, tries to drop a table, invents a number and loops forever.

The scoring asks 12 data questions and checks each answer against a query written by hand. It also checks that 10 messages reach the right agent. One data question can't be answered from this data, and the right response is to say so. Demo mode gets 4 of 12 and 5 of 10, because it is only rules.

## Limits

- This is practice data, not from a real company, and it covers January 2015 to January 2018.
- An AI model can still write SQL that runs but answers a slightly different question. The SQL is always shown so you can check it.
- The conversation is kept in memory and is lost when the app stops.

## Data and credits

The four tables come from my [late delivery analysis](https://github.com/oohhassan/late-delivery-analysis) project, which cleaned this dataset: Constante, Fabian; Silva, Fernando; Pereira, António (2019), "DataCo SMART SUPPLY CHAIN FOR BIG DATA ANALYSIS", Mendeley Data, V5, doi: [10.17632/8gx2fvg2k6.5](https://data.mendeley.com/datasets/8gx2fvg2k6/5). Licence: CC BY 4.0.

The router and three agents follow a design shared online as a whiteboard sketch.

Hassan Ijaz | [LinkedIn](https://www.linkedin.com/in/oohhassan)
