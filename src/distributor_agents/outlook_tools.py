"""
Creates real drafts in the user's Outlook Drafts folder via Microsoft Graph.
Nothing is ever sent automatically — the draft sits in Outlook until the
person clicks Send themselves.
"""

import requests
from claude_agent_sdk import tool, create_sdk_mcp_server

from outlook_auth import get_access_token

GRAPH_URL = "https://graph.microsoft.com/v1.0/me/messages"


@tool(
    "create_outlook_draft",
    "Create a real draft email in the user's Outlook Drafts folder (Microsoft "
    "Graph API). The email is NOT sent — it sits in Drafts for the person to "
    "review and send manually.",
    {
        "to_email": str,
        "to_name": str,
        "subject": str,
        "body_text": str,
    },
)
async def create_outlook_draft(args):
    token = get_access_token()
    payload = {
        "subject": args["subject"],
        "body": {"contentType": "Text", "content": args["body_text"]},
        "toRecipients": [
            {"emailAddress": {"address": args["to_email"], "name": args["to_name"]}}
        ],
        "isDraft": True,
    }
    resp = requests.post(
        GRAPH_URL,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        json=payload,
        timeout=30,
    )
    if resp.status_code >= 300:
        return {"content": [{"type": "text", "text": f"FAILED to create draft: {resp.status_code} {resp.text}"}]}

    message_id = resp.json().get("id", "")
    return {
        "content": [
            {
                "type": "text",
                "text": (
                    f"Draft created in Outlook for {args['to_name']} <{args['to_email']}>, "
                    f"subject '{args['subject']}'. Message ID: {message_id}. "
                    "Not sent — sitting in Drafts for manual review/send."
                ),
            }
        ]
    }


def get_server():
    return create_sdk_mcp_server(
        name="outlook-tools", version="1.0.0", tools=[create_outlook_draft]
    )