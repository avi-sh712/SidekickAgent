import os
from uuid import uuid4

import gradio as gr
from dotenv import load_dotenv

from sidekick import Sidekick

load_dotenv()


def new_conversation():
    return str(uuid4())


async def process_message(conversation_id, message, success_criteria, history):
    if not message.strip():
        return history
    async with Sidekick.open(local_browser=os.getenv("SIDEKICK_LOCAL_BROWSER") == "1") as agent:
        result = await agent.run(message, conversation_id, success_criteria)
    return (history or []) + [
        {"role": "user", "content": message},
        {"role": "assistant", "content": result["response"]},
        {"role": "assistant", "content": f"Evaluator ({result['status']}): {result['evaluation']}"},
    ]


with gr.Blocks(title="Sidekick") as ui:
    gr.Markdown("## Sidekick Personal Co-Worker")
    conversation_id = gr.State(value=new_conversation)
    chatbot = gr.Chatbot(label="Sidekick", height=300)
    message = gr.Textbox(show_label=False, placeholder="Your request to Sidekick")
    success_criteria = gr.Textbox(show_label=False, placeholder="What are your success criteria?")
    with gr.Row():
        reset_button = gr.Button("Reset", variant="stop")
        go_button = gr.Button("Go!", variant="primary")

    gr.on([message.submit, success_criteria.submit, go_button.click], process_message,
          [conversation_id, message, success_criteria, chatbot], chatbot, concurrency_limit=1)
    reset_button.click(lambda: ("", "", [], new_conversation()), [],
                       [message, success_criteria, chatbot, conversation_id])


if __name__ == "__main__":
    ui.launch(inbrowser=True, theme=gr.themes.Default(primary_hue="emerald"))
