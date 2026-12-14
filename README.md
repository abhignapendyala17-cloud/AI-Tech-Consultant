# AI Tech Consultant

## Project Overview
AI Tech Consultant is a project developed as part of the Business Labs technical assignment. It aims to build an AI-powered knowledge system that processes business information and retrieves relevant answers efficiently.

## Problem Statement
Business organizations maintain large amounts of information in documents, emails, and knowledge articles. Finding relevant information manually can be time-consuming.

This project aims to organize that information and make knowledge retrieval more efficient using AI and vector search techniques.

## Project Objectives
- Collect and process knowledge documents.
- Split documents into smaller chunks.
- Generate numerical embeddings from text.
- Store and search vectors.
- Retrieve the most relevant information based on user queries.

## Task 1 – Knowledge Brain

### Implemented Components
- Document processing and chunking.
- Chunk storage using JSONL.
- Vector storage using NumPy.
- Cosine similarity-based search.
- Top-K relevant result retrieval.
- Unit testing using Pytest.

### Technologies Used
- Python
- NumPy
- Pytest
- Git and GitHub

## Project Structure

```text
AI-Tech-Consultant/
│
├── task1-knowledge-brain/
│   ├── app/
│   │   ├── processing/
│   │   ├── embeddings/
│   │   └── retrieval/
│   ├── data/
│   └── tests/
│
├── .env.example
├── .gitignore
└── README.md
```

## Installation and Setup

1. Clone the repository:

```bash
git clone https://github.com/abhignapendyala17-cloud/AI-Tech-Consultant.git
```

2. Navigate to the project:

```bash
cd AI-Tech-Consultant/task1-knowledge-brain
```

3. Create a virtual environment:

```bash
python -m venv .venv
```

4. Activate the environment on Windows:

```powershell
.venv\Scripts\activate
```

5. Install dependencies (if a requirements.txt file is available):

```bash
pip install -r requirements.txt
```

## Running Tests

```bash
python -m pytest tests/ -v
```

## Project Status
Task 1 is currently under development. Real text embedding integration and end-to-end retrieval validation are pending.

## Author
Abhigna Pendyala

GitHub: https://github.com/abhignapendyala17-cloud
