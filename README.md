# 🧠 Sidekick Agent (LangGraph)

A personal **agentic sidekick** built using **LangGraph** and **LangChain**, designed to assist with research, browsing, automation, and self-directed reasoning.  
This project is **actively under development** and currently optimized for **cost-effective experimentation** using lightweight LLMs.

---

## ✨ What is this project?

This Sidekick Agent is an **LLM-powered autonomous assistant** that can:
- Search the web
- Browse pages like a real user
- Execute Python code on its own
- Manage files
- Notify me proactively
- Interact via a simple frontend

All of this is orchestrated using **LangGraph**, enabling structured, multi-step agent workflows rather than simple prompt chains.

---

## 🚀 Current Features

### 🤖 Agent Core
- Built with **LangGraph**
- Uses **LangChain Core & Community tools**
- Currently powered by **`gpt-4o-mini`** (can be swapped with other models)
- Model choice is intentionally flexible to allow **cost-efficient testing**

---

### 🧰 Tools Available to the Agent

The agent currently has access to the following tools:

- **🔔 Pushover Notification Tool**
  - Sends real-time personal notifications using a Pushover key

- **🌐 Google Search (Serper API)**
  - Fast, structured Google search results via Serper

- **🧭 Browser Automation**
  - Uses **Microsoft Playwright**
  - Chromium browser for realistic web browsing and scraping

- **📚 Wikipedia Tool**
  - From `langchain_community`
  - For factual lookups and background information

- **🐍 Python REPL Tool**
  - Allows the agent to execute Python code autonomously
  - Useful for calculations, data processing, and experimentation

- **📁 File Management System**
  - Enables reading, writing, and managing files as part of workflows

---

### 🖥️ Frontend
- Simple **Gradio UI**
- Enables direct interaction with the agent during development and testing

---

## ⚙️ Model Strategy

- Default model: **GPT-4o-mini**
- Designed to easily switch between:
  - Cheaper models for testing
  - More powerful models for advanced reasoning
- Keeps experimentation **cost-effective and flexible**

---

## 🧪 Under Active Development

The following features are **planned and currently in progress**:

- 📧 **Email Tool**
  - Send and read emails via the agent

- 📄 **PDF Reader Tool**
  - Allow the agent to read, summarize, and reason over PDFs

- 🧠 **Automatic RAG Pipeline**
  - Automatically detect frequently discussed topics
  - Build and update a retrieval knowledge base dynamically

- 💾 **Long-Term Memory**
  - Use `MemorySaver` / checkpoint-based memory
  - Persist conversation and context across sessions

- 🔄 **Improved Tool Selection & Routing**
  - Smarter decision-making on when to browse, search, or reason internally

- 🧩 **Additional Agent Improvements**
  - Better state tracking
  - Enhanced reasoning transparency
  - More robust error handling

---

## 🛠️ Tech Stack

- **Python**
- **LangGraph**
- **LangChain (Core & Community)**
- **OpenAI API**
- **Gradio**
- **Playwright (Chromium)**
- **Serper API**
- **Pushover**
- **uv** (for dependency management)

---

## 🔐 Environment Variables

This project relies on environment variables for secrets.

A sample file is provided:

```bash
.env.example
