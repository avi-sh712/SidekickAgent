# 🧠 Sidekick Agent (LangGraph)

The Maritime integration branch adds a FastAPI service, SQLite conversation checkpoints and a local Gradio frontend. Start with `uv sync --locked` and `uv run --locked python -m pytest -q`. For a model-backed session, configure `OPENAI_API_KEY` and run `uv run --locked python start.py`.

The [Maritime implementation plan](docs/maritime-plan.md) includes the repository assessment, PowerShell quickstart, container checks and deployment milestones.

The [reliability guide](docs/reliability.md) covers durable jobs, verified file writes, owner-approved notifications, hosted browsing, and the opt-in Maritime lifecycle benchmark.

A personal **agentic sidekick** built using **LangGraph** and **LangChain**, designed to assist with research, browsing, automation, and self-directed reasoning.  
This project is **actively under development** and currently optimized for **cost-effective experimentation** using lightweight LLMs.

---

## ✨ What is this project?

This Sidekick Agent is an **LLM-powered autonomous assistant** that can:
- Search the web
- Browse pages like a real user
- Manage files
- **Verify its own work** via a dedicated Reviewer Agent
- Interact via a simple frontend

All of this is orchestrated using **LangGraph**, enabling structured, multi-step agent workflows rather than simple prompt chains.



---

## 📊 Output Gallery from the original local agent

| Query | Sidekick Response | Reviewer Verdict | Evidence (Screen & Pushover) |
| :--- | :--- | :---: | :--- |
| "Find the latest price of BTC and check wikipedia for it" | "BTC is currently at $X..." | ✅ **Verified** | <img src="https://github.com/user-attachments/assets/183c0703-d082-4a53-afe7-a758b6a5c397" width="450"> |
| "Find an interesting topic on wikipedia and give me a brief intro" | "Introduction to Artificial Intelligence..." | ✅ **Verified** | <img src="https://github.com/user-attachments/assets/56cfd2c8-5b9d-412e-86e1-101305548efb" width="450"> |
| "List good hotels in NYC and send me pushover notifications" | "Found 5 top-rated hotels..." | ✅ **Verified** | <img src="https://github.com/user-attachments/assets/e9c47521-0bb8-428d-b51b-64edc25b66a0" width="450"> <br><br> **Mobile Notifications:** <br> <img src="https://github.com/user-attachments/assets/2f03d026-4e68-44fc-bd45-187deb2ca490" width="180"> <img src="https://github.com/user-attachments/assets/f050b65e-6669-483a-bacc-ae1c429f12f0" width="180"> |

---

## 🤖 Agent Core
- **Framework:** Built with **LangGraph** for stateful, cyclic orchestration.
- **Multi-Agent Logic:** Features a **Primary Agent** for task execution and a **Reviewer Agent** for final verification.
- **Verification Layer:** The Reviewer Agent intercepts the output, checks it against the original user query, and confirms accuracy before the final response is delivered.
- **Model:** Optimized for **`gpt-4o-mini`** to ensure high-speed reasoning with minimal API costs.

---

## 🧰 Tools Available to the Agent

- **🌐 Google Search (Serper API)**
  - Fast, structured Google search results via Serper.
- **🧭 Browser Automation**
  - Local Gradio sessions can opt into headless Chromium with Playwright.
- **📚 Wikipedia Tool**
  - For factual lookups and background information.
- **📁 File Management System**
  - Enables reading, writing, and managing local files as part of workflows.

---

## 🖥️ Frontend
- Simple **Gradio UI**
- Enables direct interaction with the agent during development and testing.

---

## ⚙️ Model Strategy
- **Default model:** GPT-4o-mini
- Designed to easily switch between cheaper models for testing and powerful models for advanced reasoning.

---

## 🧪 Under Active Development
- 📧 **Email Tool:** Send and read emails via the agent.
- 📄 **PDF Reader Tool:** Allow the agent to summarize and reason over PDFs.
- 🧠 **Automatic RAG Pipeline:** Build and update a retrieval knowledge base dynamically.
- 💾 **Conversation memory:** SQLite checkpoints retain history across restarts.
- 🔄 **Improved Routing:** Smarter decision-making between browsing, searching, or internal reasoning.

---

## 🛠️ Tech Stack
- **Python**
- **LangGraph** & **LangChain**
- **OpenAI API**
- **Gradio**
- **Playwright (Chromium)**
- **Serper API** (optional)
- **uv** (for dependency management)

---

## 🔐 Environment Variables
This project relies on environment variables for secrets. A sample file is provided in `.env.example`.
