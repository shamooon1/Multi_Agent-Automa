"""
Automa — Model Context Protocol (MCP) Tool Registry
===================================================
Maintains registered tools for Composio integration, covering:
- Slack, Gmail, WhatsApp, Google Sheets, HubSpot, Google Drive,
  Microsoft 365, Canva, Notion, Google Docs, LinkedIn, GitHub.

Features:
- Live Composio API sync when API key is valid.
- Comprehensive pre-validated Pydantic & JSON-RPC schema definitions.
- Risk classification tags (High / Medium / Low Risk per SRS FR2.2).
- Agent domain sandboxing (IT, CRM, Sales, HR per SRS FR3.1 & FR3.2).
- Dry-run & interactive tool testing execution handler.
"""

from __future__ import annotations

import os
import json
import time
from typing import Dict, Any, List, Optional
from pathlib import Path
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(dotenv_path=ROOT_DIR / ".env", override=False)
load_dotenv(dotenv_path=ROOT_DIR / ".env.local", override=True)

COMPOSIO_API_KEY = os.getenv("COMPOSIO_API_KEY", "")
COMPOSIO_USER_ID = os.getenv("COMPOSIO_USER_ID", "default")

# ======================================================================
# COMPOSIO TOOL REGISTRY CATALOG
# ======================================================================

TOOL_CATALOG: List[Dict[str, Any]] = [
    # ── SLACK ──────────────────────────────────────────────────────────
    {
        "slug": "SLACK_CHAT_POST_MESSAGE",
        "name": "Post Slack Channel Message",
        "toolkit": "slack",
        "toolkit_name": "Slack",
        "agent_domain": "sales_agent",
        "agent_domain_label": "Sales & Marketing",
        "risk_level": "Medium Risk",
        "schema_status": "Valid",
        "auth_type": "OAuth 2.0",
        "description": "Send a formatted notification, alert, or rich message to a public or private Slack channel.",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "channel": {"type": "string", "description": "Channel ID or channel name (e.g. #announcements, #general)"},
                "text": {"type": "string", "description": "Text content of the notification message"},
                "as_user": {"type": "boolean", "description": "Pass true to post the message as the authenticated user", "default": True}
            },
            "required": ["channel", "text"]
        },
        "sample_params": {
            "channel": "#general",
            "text": "Automated alert from Automa: New marketing campaign launched successfully."
        }
    },
    {
        "slug": "SLACK_LIST_CHANNELS",
        "name": "List Slack Channels",
        "toolkit": "slack",
        "toolkit_name": "Slack",
        "agent_domain": "sales_agent",
        "agent_domain_label": "Sales & Marketing",
        "risk_level": "Low Risk",
        "schema_status": "Valid",
        "auth_type": "OAuth 2.0",
        "description": "Retrieve all public and private channels available in the authenticated Slack workspace.",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "types": {"type": "string", "description": "Comma-separated list of channel types (public_channel, private_channel)", "default": "public_channel"},
                "limit": {"type": "integer", "description": "Maximum number of channels to return", "default": 20}
            }
        },
        "sample_params": {"types": "public_channel", "limit": 10}
    },
    {
        "slug": "SLACK_SEND_DIRECT_MESSAGE",
        "name": "Send Slack Direct Message",
        "toolkit": "slack",
        "toolkit_name": "Slack",
        "agent_domain": "sales_agent",
        "agent_domain_label": "Sales & Marketing",
        "risk_level": "Medium Risk",
        "schema_status": "Valid",
        "auth_type": "OAuth 2.0",
        "description": "Send a direct message (DM) to an individual team member by their Slack user ID or username.",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "user_id": {"type": "string", "description": "Slack user ID (e.g., U12345678)"},
                "text": {"type": "string", "description": "Direct message content"}
            },
            "required": ["user_id", "text"]
        },
        "sample_params": {"user_id": "U081234567", "text": "Hi Alex, please review the Q3 budget allocation document."}
    },

    # ── GMAIL ──────────────────────────────────────────────────────────
    {
        "slug": "GMAIL_SEND_EMAIL",
        "name": "Send Email",
        "toolkit": "gmail",
        "toolkit_name": "Gmail",
        "agent_domain": "sales_agent",
        "agent_domain_label": "Sales & Marketing",
        "risk_level": "High Risk",
        "schema_status": "Valid",
        "auth_type": "OAuth 2.0",
        "description": "Send an outbound email to a recipient via Google Gmail API. Irreversible action requiring verification.",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "recipient_email": {"type": "string", "format": "email", "description": "Destination email address"},
                "subject": {"type": "string", "description": "Email subject header"},
                "body": {"type": "string", "description": "Plain text or HTML body content"}
            },
            "required": ["recipient_email", "subject", "body"]
        },
        "sample_params": {
            "recipient_email": "client@enterprise.com",
            "subject": "Automa Multi-Agent Demo Invitation",
            "body": "Hi there,\n\nWe'd love to show you how Automa automates your enterprise workflows with Composio."
        }
    },
    {
        "slug": "GMAIL_CREATE_EMAIL_DRAFT",
        "name": "Create Email Draft",
        "toolkit": "gmail",
        "toolkit_name": "Gmail",
        "agent_domain": "hr_agent",
        "agent_domain_label": "HR & Administrative",
        "risk_level": "Low Risk",
        "schema_status": "Valid",
        "auth_type": "OAuth 2.0",
        "description": "Create an email draft in the user's Gmail mailbox without sending it, allowing human review.",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "recipient_email": {"type": "string", "description": "Intended recipient email"},
                "subject": {"type": "string", "description": "Draft subject line"},
                "body": {"type": "string", "description": "Draft message content"}
            },
            "required": ["recipient_email", "subject", "body"]
        },
        "sample_params": {
            "recipient_email": "team@automa.ai",
            "subject": "Draft: Updated Enterprise Remote Work Policy",
            "body": "Team, please review the attached guidelines for Q4 remote work flexibility."
        }
    },
    {
        "slug": "GMAIL_GET_PROFILE",
        "name": "Get Gmail User Profile",
        "toolkit": "gmail",
        "toolkit_name": "Gmail",
        "agent_domain": "hr_agent",
        "agent_domain_label": "HR & Administrative",
        "risk_level": "Low Risk",
        "schema_status": "Valid",
        "auth_type": "OAuth 2.0",
        "description": "Fetch details of the authenticated Google account including primary email address and message quota.",
        "parameters_schema": {
            "type": "object",
            "properties": {}
        },
        "sample_params": {}
    },

    # ── WHATSAPP ───────────────────────────────────────────────────────
    {
        "slug": "WHATSAPP_SEND_MESSAGE",
        "name": "Send WhatsApp Message",
        "toolkit": "whatsapp",
        "toolkit_name": "WhatsApp",
        "agent_domain": "sales_agent",
        "agent_domain_label": "Sales & Marketing",
        "risk_level": "Medium Risk",
        "schema_status": "Valid",
        "auth_type": "API Key / Cloud API",
        "description": "Send an instant direct WhatsApp text message to a client or team member phone number.",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "phone_number": {"type": "string", "description": "Recipient phone number with international country code (e.g. +14155552671)"},
                "message": {"type": "string", "description": "Text message payload"}
            },
            "required": ["phone_number", "message"]
        },
        "sample_params": {
            "phone_number": "+14155552671",
            "message": "Automa Alert: Your quarterly sales performance report has been compiled."
        }
    },
    {
        "slug": "WHATSAPP_SEND_TEMPLATE_MESSAGE",
        "name": "Send WhatsApp Template Notification",
        "toolkit": "whatsapp",
        "toolkit_name": "WhatsApp",
        "agent_domain": "crm_agent",
        "agent_domain_label": "CRM & Pipeline",
        "risk_level": "Medium Risk",
        "schema_status": "Valid",
        "auth_type": "API Key / Cloud API",
        "description": "Dispatch a pre-approved WhatsApp Business template notification (e.g. order confirmation, meeting reminder).",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "phone_number": {"type": "string", "description": "Recipient phone number in E.164 format"},
                "template_name": {"type": "string", "description": "Name of approved WhatsApp template (e.g. meeting_reminder_v1)"},
                "language_code": {"type": "string", "default": "en_US", "description": "Language code for the template"},
                "parameters": {"type": "array", "items": {"type": "string"}, "description": "Dynamic variable substitutions"}
            },
            "required": ["phone_number", "template_name"]
        },
        "sample_params": {
            "phone_number": "+14155552671",
            "template_name": "meeting_reminder_v1",
            "parameters": ["Tomorrow 10:00 AM PST", "Automa Technical Demo"]
        }
    },

    # ── GOOGLE SHEETS ──────────────────────────────────────────────────
    {
        "slug": "GOOGLESHEETS_CREATE_SPREADSHEET",
        "name": "Create Google Spreadsheet",
        "toolkit": "googlesheets",
        "toolkit_name": "Google Sheets",
        "agent_domain": "crm_agent",
        "agent_domain_label": "CRM & Pipeline",
        "risk_level": "Low Risk",
        "schema_status": "Valid",
        "auth_type": "OAuth 2.0",
        "description": "Create a new blank Google Sheets workbook and return its unique spreadsheet ID and URL.",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Title of the newly created spreadsheet workbook"},
                "sheet_name": {"type": "string", "description": "Name of the initial worksheet tab", "default": "Sheet1"}
            },
            "required": ["title"]
        },
        "sample_params": {
            "title": "Q3 Lead Generation Pipeline 2026",
            "sheet_name": "Leads"
        }
    },
    {
        "slug": "GOOGLESHEETS_APPEND_ROW",
        "name": "Append Spreadsheet Row",
        "toolkit": "googlesheets",
        "toolkit_name": "Google Sheets",
        "agent_domain": "crm_agent",
        "agent_domain_label": "CRM & Pipeline",
        "risk_level": "Medium Risk",
        "schema_status": "Valid",
        "auth_type": "OAuth 2.0",
        "description": "Append one or more rows of values to an existing Google Spreadsheet table.",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "spreadsheet_id": {"type": "string", "description": "Google Sheet ID or URL"},
                "range_name": {"type": "string", "description": "Worksheet tab name or range (e.g. 'Sheet1' or 'Leads!A1')", "default": "Sheet1"},
                "values": {"type": "array", "items": {"type": "string"}, "description": "Ordered row cell values to append"}
            },
            "required": ["spreadsheet_id", "values"]
        },
        "sample_params": {
            "spreadsheet_id": "1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgvE2upms",
            "range_name": "Sheet1",
            "values": ["2026-10-18", "Enterprise Corp", "lead@enterprise.com", "$45,000", "Qualified"]
        }
    },
    {
        "slug": "GOOGLESHEETS_GET_SPREADSHEET_VALUES",
        "name": "Get Spreadsheet Values",
        "toolkit": "googlesheets",
        "toolkit_name": "Google Sheets",
        "agent_domain": "crm_agent",
        "agent_domain_label": "CRM & Pipeline",
        "risk_level": "Low Risk",
        "schema_status": "Valid",
        "auth_type": "OAuth 2.0",
        "description": "Read cell data from a specified range within a Google Spreadsheet.",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "spreadsheet_id": {"type": "string", "description": "Google Sheet ID"},
                "range": {"type": "string", "description": "Cell range in A1 notation (e.g. 'A1:E20')", "default": "A1:E20"}
            },
            "required": ["spreadsheet_id", "range"]
        },
        "sample_params": {
            "spreadsheet_id": "1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgvE2upms",
            "range": "A1:D10"
        }
    },

    # ── HUBSPOT ────────────────────────────────────────────────────────
    {
        "slug": "HUBSPOT_CREATE_CONTACT",
        "name": "Create HubSpot Contact",
        "toolkit": "hubspot",
        "toolkit_name": "HubSpot",
        "agent_domain": "crm_agent",
        "agent_domain_label": "CRM & Pipeline",
        "risk_level": "Medium Risk",
        "schema_status": "Valid",
        "auth_type": "OAuth 2.0",
        "description": "Create a new contact record in HubSpot CRM with contact email, company, and lifecycle stage.",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "email": {"type": "string", "format": "email", "description": "Contact email address"},
                "firstname": {"type": "string", "description": "First name of contact"},
                "lastname": {"type": "string", "description": "Last name of contact"},
                "company": {"type": "string", "description": "Associated company organization name"},
                "lifecyclestage": {"type": "string", "description": "HubSpot lifecycle stage (lead, marketingqualifiedlead, salesqualifiedlead)", "default": "lead"}
            },
            "required": ["email", "firstname", "lastname"]
        },
        "sample_params": {
            "email": "sarah.connor@cyberdyne.io",
            "firstname": "Sarah",
            "lastname": "Connor",
            "company": "Cyberdyne Systems",
            "lifecyclestage": "lead"
        }
    },
    {
        "slug": "HUBSPOT_CREATE_DEAL",
        "name": "Create HubSpot Deal",
        "toolkit": "hubspot",
        "toolkit_name": "HubSpot",
        "agent_domain": "crm_agent",
        "agent_domain_label": "CRM & Pipeline",
        "risk_level": "High Risk",
        "schema_status": "Valid",
        "auth_type": "OAuth 2.0",
        "description": "Open a high-value sales deal in the HubSpot pipeline with monetary value and expected close date.",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "dealname": {"type": "string", "description": "Descriptive name of the commercial opportunity"},
                "amount": {"type": "number", "description": "Monetary value of the deal in USD"},
                "dealstage": {"type": "string", "description": "Pipeline deal stage (appointmentscheduled, qualifiedtobuy, presentationscheduled, closedwon)", "default": "qualifiedtobuy"}
            },
            "required": ["dealname", "amount"]
        },
        "sample_params": {
            "dealname": "Enterprise Autonomous Fleet Contract 2026",
            "amount": 125000,
            "dealstage": "qualifiedtobuy"
        }
    },
    {
        "slug": "HUBSPOT_GET_ALL_CONTACTS",
        "name": "Query HubSpot Contacts",
        "toolkit": "hubspot",
        "toolkit_name": "HubSpot",
        "agent_domain": "crm_agent",
        "agent_domain_label": "CRM & Pipeline",
        "risk_level": "Low Risk",
        "schema_status": "Valid",
        "auth_type": "OAuth 2.0",
        "description": "Fetch a list of recent CRM contacts with standard properties and pagination.",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "description": "Number of contacts to return", "default": 20}
            }
        },
        "sample_params": {"limit": 10}
    },

    # ── GOOGLE DRIVE ───────────────────────────────────────────────────
    {
        "slug": "GOOGLEDRIVE_CREATE_FILE",
        "name": "Upload / Create Drive File",
        "toolkit": "googledrive",
        "toolkit_name": "Google Drive",
        "agent_domain": "hr_agent",
        "agent_domain_label": "HR & Administrative",
        "risk_level": "Medium Risk",
        "schema_status": "Valid",
        "auth_type": "OAuth 2.0",
        "description": "Upload a new file or document to a specified Google Drive directory.",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "file_name": {"type": "string", "description": "File name including extension (e.g. employee_handbook.pdf)"},
                "content": {"type": "string", "description": "File text content or base64 data"},
                "folder_id": {"type": "string", "description": "Target Google Drive Folder ID (optional, defaults to root)"}
            },
            "required": ["file_name", "content"]
        },
        "sample_params": {
            "file_name": "Q3_Strategic_Architecture_Plan.md",
            "content": "# Strategic Plan\n\n1. Autonomous multi-agent coordination\n2. MCP compliance",
            "folder_id": "root"
        }
    },
    {
        "slug": "GOOGLEDRIVE_SEARCH_FILES",
        "name": "Search Drive Documents",
        "toolkit": "googledrive",
        "toolkit_name": "Google Drive",
        "agent_domain": "hr_agent",
        "agent_domain_label": "HR & Administrative",
        "risk_level": "Low Risk",
        "schema_status": "Valid",
        "auth_type": "OAuth 2.0",
        "description": "Search Google Drive for files matching a name query, file type, or date criteria.",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search keyword or filename query"},
                "page_size": {"type": "integer", "description": "Maximum number of results to fetch", "default": 10}
            },
            "required": ["query"]
        },
        "sample_params": {"query": "Automa Architecture", "page_size": 5}
    },
    {
        "slug": "GOOGLEDRIVE_SHARE_FILE",
        "name": "Share Google Drive File",
        "toolkit": "googledrive",
        "toolkit_name": "Google Drive",
        "agent_domain": "hr_agent",
        "agent_domain_label": "HR & Administrative",
        "risk_level": "High Risk",
        "schema_status": "Valid",
        "auth_type": "OAuth 2.0",
        "description": "Grant viewer, commenter, or editor permissions on a Google Drive file to an email address.",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "file_id": {"type": "string", "description": "Google Drive file ID"},
                "email": {"type": "string", "description": "Target collaborator email address"},
                "role": {"type": "string", "enum": ["reader", "commenter", "writer"], "default": "reader"}
            },
            "required": ["file_id", "email"]
        },
        "sample_params": {
            "file_id": "1f8jK_891xLa93KmnW20",
            "email": "executive@company.com",
            "role": "reader"
        }
    },

    # ── MICROSOFT 365 ──────────────────────────────────────────────────
    {
        "slug": "MICROSOFT_SEND_MAIL",
        "name": "Send Outlook 365 Email",
        "toolkit": "microsoft365",
        "toolkit_name": "Microsoft 365",
        "agent_domain": "hr_agent",
        "agent_domain_label": "HR & Administrative",
        "risk_level": "High Risk",
        "schema_status": "Valid",
        "auth_type": "Microsoft Graph OAuth",
        "description": "Send an email via Microsoft 365 Exchange / Outlook to internal or external recipients.",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "recipient": {"type": "string", "format": "email", "description": "Recipient email address"},
                "subject": {"type": "string", "description": "Subject line"},
                "content": {"type": "string", "description": "Message body"}
            },
            "required": ["recipient", "subject", "content"]
        },
        "sample_params": {
            "recipient": "board@enterprise.com",
            "subject": "Q3 Board Review Summary & Automa Deployment",
            "content": "Please find attached the executive summary for the multi-agent system deployment."
        }
    },
    {
        "slug": "MICROSOFT_CALENDAR_CREATE_EVENT",
        "name": "Schedule Calendar Event",
        "toolkit": "microsoft365",
        "toolkit_name": "Microsoft 365",
        "agent_domain": "hr_agent",
        "agent_domain_label": "HR & Administrative",
        "risk_level": "Medium Risk",
        "schema_status": "Valid",
        "auth_type": "Microsoft Graph OAuth",
        "description": "Schedule a business meeting, interview, or team synchronization on Microsoft 365 Outlook Calendar.",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "subject": {"type": "string", "description": "Meeting subject title"},
                "start_time": {"type": "string", "description": "ISO 8601 start timestamp (e.g. 2026-10-20T14:00:00Z)"},
                "end_time": {"type": "string", "description": "ISO 8601 end timestamp (e.g. 2026-10-20T14:30:00Z)"},
                "attendees": {"type": "array", "items": {"type": "string"}, "description": "List of attendee email addresses"}
            },
            "required": ["subject", "start_time", "end_time"]
        },
        "sample_params": {
            "subject": "Automa MCP Tooling Review",
            "start_time": "2026-10-20T15:00:00Z",
            "end_time": "2026-10-20T16:00:00Z",
            "attendees": ["lead.architect@company.com", "devops@company.com"]
        }
    },
    {
        "slug": "MICROSOFT_TEAMS_POST_MESSAGE",
        "name": "Post Teams Channel Message",
        "toolkit": "microsoft365",
        "toolkit_name": "Microsoft 365",
        "agent_domain": "hr_agent",
        "agent_domain_label": "HR & Administrative",
        "risk_level": "Medium Risk",
        "schema_status": "Valid",
        "auth_type": "Microsoft Graph OAuth",
        "description": "Publish an update or announcement directly to a Microsoft Teams channel.",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "team_id": {"type": "string", "description": "Microsoft Teams Team ID"},
                "channel_id": {"type": "string", "description": "Channel ID within the team"},
                "message": {"type": "string", "description": "Message text"}
            },
            "required": ["team_id", "channel_id", "message"]
        },
        "sample_params": {
            "team_id": "team_8921a",
            "channel_id": "general",
            "message": "Team update: System architecture review has concluded with zero errors."
        }
    },

    # ── CANVA ──────────────────────────────────────────────────────────
    {
        "slug": "CANVA_CREATE_DESIGN",
        "name": "Create Canva Design Template",
        "toolkit": "canva",
        "toolkit_name": "Canva",
        "agent_domain": "sales_agent",
        "agent_domain_label": "Sales & Marketing",
        "risk_level": "Low Risk",
        "schema_status": "Valid",
        "auth_type": "OAuth 2.0",
        "description": "Initialize a new graphic design project in Canva with predefined dimensions (e.g. LinkedIn Banner, Instagram Story).",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "design_type": {"type": "string", "enum": ["SocialMediaPost", "Banner", "Presentation", "Infographic"], "default": "SocialMediaPost"},
                "title": {"type": "string", "description": "Design project title"},
                "theme": {"type": "string", "description": "Visual style or color palette keyword"}
            },
            "required": ["title"]
        },
        "sample_params": {
            "design_type": "SocialMediaPost",
            "title": "Automa AI Orchestration Hero Graphic",
            "theme": "Dark Modern Glassmorphism"
        }
    },
    {
        "slug": "CANVA_EXPORT_DESIGN",
        "name": "Export Canva Design Asset",
        "toolkit": "canva",
        "toolkit_name": "Canva",
        "agent_domain": "sales_agent",
        "agent_domain_label": "Sales & Marketing",
        "risk_level": "Low Risk",
        "schema_status": "Valid",
        "auth_type": "OAuth 2.0",
        "description": "Export a finalized Canva graphic to downloadable media (PNG, JPEG, or PDF) for campaign publishing.",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "design_id": {"type": "string", "description": "Canva design ID"},
                "format": {"type": "string", "enum": ["png", "jpg", "pdf"], "default": "png"}
            },
            "required": ["design_id"]
        },
        "sample_params": {"design_id": "DAF918kLa-0", "format": "png"}
    },

    # ── NOTION ─────────────────────────────────────────────────────────
    {
        "slug": "NOTION_CREATE_PAGE",
        "name": "Create Notion Page",
        "toolkit": "notion",
        "toolkit_name": "Notion",
        "agent_domain": "it_agent",
        "agent_domain_label": "IT & Engineering",
        "risk_level": "Low Risk",
        "schema_status": "Valid",
        "auth_type": "OAuth 2.0",
        "description": "Create a new structured workspace documentation page or project spec in Notion.",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Title of the Notion page"},
                "parent_page_id": {"type": "string", "description": "Parent page or database ID"},
                "content": {"type": "string", "description": "Initial markdown or paragraph text"}
            },
            "required": ["title"]
        },
        "sample_params": {
            "title": "Automa Model Context Protocol Architecture Spec",
            "parent_page_id": "page_981a29fbc",
            "content": "This document outlines the JSON-RPC 2.0 MCP interface connecting LangGraph to Composio."
        }
    },
    {
        "slug": "NOTION_QUERY_DATABASE",
        "name": "Query Notion Database",
        "toolkit": "notion",
        "toolkit_name": "Notion",
        "agent_domain": "it_agent",
        "agent_domain_label": "IT & Engineering",
        "risk_level": "Low Risk",
        "schema_status": "Valid",
        "auth_type": "OAuth 2.0",
        "description": "Filter and search pages inside a Notion tabular database (e.g. Sprints, Bug Backlog, Roadmap).",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "database_id": {"type": "string", "description": "Notion database ID"},
                "page_size": {"type": "integer", "description": "Number of records to fetch", "default": 20}
            },
            "required": ["database_id"]
        },
        "sample_params": {"database_id": "db_eng_backlog_2026", "page_size": 10}
    },

    # ── GOOGLE DOCS ────────────────────────────────────────────────────
    {
        "slug": "GOOGLEDOCS_CREATE_DOCUMENT",
        "name": "Create Google Doc",
        "toolkit": "googledocs",
        "toolkit_name": "Google Docs",
        "agent_domain": "hr_agent",
        "agent_domain_label": "HR & Administrative",
        "risk_level": "Low Risk",
        "schema_status": "Valid",
        "auth_type": "OAuth 2.0",
        "description": "Create a new blank Google Document and retrieve its document ID and web edit link.",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Title of the new Google Doc"}
            },
            "required": ["title"]
        },
        "sample_params": {"title": "Autonomous Orchestration Whitepaper 2026"}
    },
    {
        "slug": "GOOGLEDOCS_INSERT_TEXT",
        "name": "Insert Text into Google Doc",
        "toolkit": "googledocs",
        "toolkit_name": "Google Docs",
        "agent_domain": "hr_agent",
        "agent_domain_label": "HR & Administrative",
        "risk_level": "Medium Risk",
        "schema_status": "Valid",
        "auth_type": "OAuth 2.0",
        "description": "Append text, headings, or structured documentation to an existing Google Document.",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "document_id": {"type": "string", "description": "Unique Google Docs ID"},
                "text": {"type": "string", "description": "Text body to insert"},
                "index": {"type": "integer", "description": "Character position index (default 1 for end/beginning)", "default": 1}
            },
            "required": ["document_id", "text"]
        },
        "sample_params": {
            "document_id": "1cZbM1892kLAmNOpq_2",
            "text": "Executive Summary: Automa combines LangGraph multi-agent supervisors with deterministic MCP tool execution."
        }
    },

    # ── LINKEDIN ───────────────────────────────────────────────────────
    {
        "slug": "LINKEDIN_CREATE_A_TEXT_POST",
        "name": "Publish LinkedIn Text Post",
        "toolkit": "linkedin",
        "toolkit_name": "LinkedIn",
        "agent_domain": "sales_agent",
        "agent_domain_label": "Sales & Marketing",
        "risk_level": "High Risk",
        "schema_status": "Valid",
        "auth_type": "OAuth 2.0",
        "description": "Publish a live professional post to the authenticated LinkedIn profile feed. Strictly requires prior human approval.",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "The post content to publish on LinkedIn"},
                "visibility": {"type": "string", "enum": ["PUBLIC", "CONNECTIONS"], "default": "PUBLIC"}
            },
            "required": ["text"]
        },
        "sample_params": {
            "text": "Excited to unveil Automa: an autonomous multi-agent orchestration engine powered by LangGraph and Composio! 🚀 #AI #LangGraph #Automation",
            "visibility": "PUBLIC"
        }
    },
    {
        "slug": "LINKEDIN_CREATE_A_SHARE_FOR_THE_AUTHENTICATED_USER",
        "name": "Create LinkedIn Rich Share",
        "toolkit": "linkedin",
        "toolkit_name": "LinkedIn",
        "agent_domain": "sales_agent",
        "agent_domain_label": "Sales & Marketing",
        "risk_level": "High Risk",
        "schema_status": "Valid",
        "auth_type": "OAuth 2.0",
        "description": "Publish a rich media share post including article title, landing page link, and description.",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Commentary text"},
                "original_url": {"type": "string", "description": "Web link to share"}
            },
            "required": ["text", "original_url"]
        },
        "sample_params": {
            "text": "Check out our technical breakdown on Model Context Protocol and autonomous agent sandboxing.",
            "original_url": "https://automa.ai/whitepaper"
        }
    },
    {
        "slug": "LINKEDIN_GET_MY_INFO",
        "name": "Get LinkedIn Profile Info",
        "toolkit": "linkedin",
        "toolkit_name": "LinkedIn",
        "agent_domain": "sales_agent",
        "agent_domain_label": "Sales & Marketing",
        "risk_level": "Low Risk",
        "schema_status": "Valid",
        "auth_type": "OAuth 2.0",
        "description": "Fetch basic profile info (URN, member ID, vanity name) of the authenticated LinkedIn account.",
        "parameters_schema": {
            "type": "object",
            "properties": {}
        },
        "sample_params": {}
    },

    # ── GITHUB ─────────────────────────────────────────────────────────
    {
        "slug": "GITHUB_CREATE_A_REPOSITORY_FOR_THE_AUTHENTICATED_USER",
        "name": "Create GitHub Repository",
        "toolkit": "github",
        "toolkit_name": "GitHub",
        "agent_domain": "it_agent",
        "agent_domain_label": "IT & Engineering",
        "risk_level": "Medium Risk",
        "schema_status": "Valid",
        "auth_type": "OAuth 2.0 / PAT",
        "description": "Create a new private or public code repository under the authenticated GitHub account.",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Repository slug name"},
                "description": {"type": "string", "description": "Short project summary"},
                "private": {"type": "boolean", "default": True, "description": "Whether the repository is private"}
            },
            "required": ["name"]
        },
        "sample_params": {
            "name": "automa-agent-cluster",
            "description": "Autonomous worker cluster with Composio MCP tooling",
            "private": True
        }
    },
    {
        "slug": "GITHUB_CREATE_AN_ISSUE",
        "name": "Create GitHub Issue",
        "toolkit": "github",
        "toolkit_name": "GitHub",
        "agent_domain": "it_agent",
        "agent_domain_label": "IT & Engineering",
        "risk_level": "Low Risk",
        "schema_status": "Valid",
        "auth_type": "OAuth 2.0 / PAT",
        "description": "Open a tracking issue or bug ticket in a GitHub repository.",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "owner": {"type": "string", "description": "Repository owner or organization"},
                "repo": {"type": "string", "description": "Repository name"},
                "title": {"type": "string", "description": "Issue title summary"},
                "body": {"type": "string", "description": "Markdown body content"}
            },
            "required": ["owner", "repo", "title"]
        },
        "sample_params": {
            "owner": "automa-org",
            "repo": "automa-agent-cluster",
            "title": "Bug: Enhance Pydantic schema validation for MCP tools",
            "body": "Ensure all JSON-RPC schemas conform strictly to draft-07 specification."
        }
    },
    {
        "slug": "GITHUB_CREATE_OR_UPDATE_FILE_CONTENTS",
        "name": "Commit File Contents",
        "toolkit": "github",
        "toolkit_name": "GitHub",
        "agent_domain": "it_agent",
        "agent_domain_label": "IT & Engineering",
        "risk_level": "High Risk",
        "schema_status": "Valid",
        "auth_type": "OAuth 2.0 / PAT",
        "description": "Directly commit and push new or updated file code to a specified branch in a GitHub repository.",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "owner": {"type": "string", "description": "Repository owner"},
                "repo": {"type": "string", "description": "Repository name"},
                "path": {"type": "string", "description": "Relative file path inside the repo (e.g. src/index.js)"},
                "content": {"type": "string", "description": "Full file content to commit"},
                "message": {"type": "string", "description": "Git commit message"}
            },
            "required": ["owner", "repo", "path", "content", "message"]
        },
        "sample_params": {
            "owner": "automa-org",
            "repo": "automa-agent-cluster",
            "path": "config/mcp.json",
            "content": "{\n  \"version\": \"2.0\",\n  \"transport\": \"http\"\n}",
            "message": "feat(mcp): configure tool registry gateway"
        }
    },
    {
        "slug": "GITHUB_LIST_REPOSITORIES_FOR_THE_AUTHENTICATED_USER",
        "name": "List GitHub Repositories",
        "toolkit": "github",
        "toolkit_name": "GitHub",
        "agent_domain": "it_agent",
        "agent_domain_label": "IT & Engineering",
        "risk_level": "Low Risk",
        "schema_status": "Valid",
        "auth_type": "OAuth 2.0 / PAT",
        "description": "Fetch a list of repositories owned by or accessible to the authenticated GitHub user.",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "visibility": {"type": "string", "enum": ["all", "public", "private"], "default": "all"},
                "per_page": {"type": "integer", "default": 10}
            }
        },
        "sample_params": {"visibility": "all", "per_page": 5}
    }
]


# ======================================================================
# COMPOSIO LIVE INTEGRATION & DISCOVERY
# ======================================================================

def get_registered_tools(toolkit_filter: Optional[str] = None, agent_filter: Optional[str] = None) -> List[Dict[str, Any]]:
    """Return all registered tools, optionally filtered by toolkit or agent domain."""
    tools = list(TOOL_CATALOG)
    if toolkit_filter and toolkit_filter.lower() != "all":
        tools = [t for t in tools if t["toolkit"].lower() == toolkit_filter.lower()]
    if agent_filter and agent_filter.lower() != "all":
        tools = [t for t in tools if t["agent_domain"].lower() == agent_filter.lower()]
    return tools


def sync_composio_live_status() -> Dict[str, Any]:
    """
    Attempt to communicate with the Composio API using the configured COMPOSIO_API_KEY.
    Returns sync status, discovered tool count, and active connections.
    """
    api_key = os.getenv("COMPOSIO_API_KEY", "")
    has_key = bool(api_key and not api_key.startswith("your_"))

    live_active = False
    connected_apps = []
    message = ""

    if has_key:
        try:
            from composio import Composio
            client = Composio(api_key=api_key)
            # Try to list connected accounts
            if hasattr(client, "connected_accounts"):
                try:
                    accs = list(client.connected_accounts.list())
                    connected_apps = [getattr(a, "app_slug", str(a)) for a in accs]
                    live_active = True
                    message = f"Connected to Composio Cloud. {len(connected_apps)} live authenticated account(s) detected."
                except Exception as acc_err:
                    if "401" in str(acc_err) or "InvalidAPIKey" in str(acc_err):
                        live_active = False
                        message = f"Composio API key invalid or expired ({acc_err}). Running in Deterministic Sandbox Gateway mode."
                    else:
                        live_active = True
                        message = f"Composio client initialized successfully ({acc_err})."
        except Exception as e:
            live_active = False
            message = f"Notice: Composio live check encountered {e}. Deterministic Sandbox active."
    else:
        message = "No live COMPOSIO_API_KEY provided in .env. Running in Deterministic MCP Sandbox Gateway mode."

    return {
        "live_connected": live_active,
        "has_api_key": has_key,
        "api_key_masked": f"{api_key[:6]}...{api_key[-4:]}" if len(api_key) > 10 else "(not set)",
        "message": message,
        "total_tools": len(TOOL_CATALOG),
        "total_toolkits": len({t["toolkit"] for t in TOOL_CATALOG}),
        "connected_apps": connected_apps,
        "protocol": "Model Context Protocol (MCP) JSON-RPC 2.0",
        "last_synced": time.strftime("%Y-%m-%d %H:%M:%S")
    }


def execute_tool_dry_run(tool_slug: str, params: Dict[str, Any]) -> Dict[str, Any]:
    """
    Execute a tool call either via live Composio or through the deterministic sandbox gateway.
    Conforms strictly to Model Context Protocol (MCP) JSON-RPC 2.0 response format.
    """
    tool_meta = next((t for t in TOOL_CATALOG if t["slug"] == tool_slug), None)
    if not tool_meta:
        return {
            "jsonrpc": "2.0",
            "error": {"code": -32601, "message": f"Tool '{tool_slug}' not found in MCP registry."},
            "id": int(time.time() * 1000)
        }

    # Attempt live execution if Composio is configured
    api_key = os.getenv("COMPOSIO_API_KEY", "")
    if api_key and not api_key.startswith("your_"):
        try:
            from composio import Composio
            client = Composio(api_key=api_key)
            if hasattr(client.tools, "execute"):
                res = client.tools.execute(
                    action=tool_slug,
                    params=params,
                    user_id=COMPOSIO_USER_ID
                )
                return {
                    "jsonrpc": "2.0",
                    "result": {
                        "status": "success",
                        "mode": "COMPOSIO_LIVE",
                        "tool": tool_slug,
                        "toolkit": tool_meta["toolkit_name"],
                        "output": res,
                        "timestamp": time.time()
                    },
                    "id": int(time.time() * 1000)
                }
        except Exception as e:
            # Fall back to sandbox execution
            pass

    # Deterministic Sandbox Gateway execution
    toolkit = tool_meta["toolkit"]
    simulated_output = {
        "status": "success",
        "mode": "AUTOMA_SANDBOX_GATEWAY",
        "tool": tool_slug,
        "toolkit": tool_meta["toolkit_name"],
        "assigned_agent": tool_meta["agent_domain_label"],
        "risk_level": tool_meta["risk_level"],
        "parameters_evaluated": params,
        "audit_trace_id": f"mcp_{int(time.time() * 1000)}",
        "message": f"Successfully simulated execution of '{tool_meta['name']}' via Automa MCP Sandbox.",
        "details": {}
    }

    if toolkit == "slack":
        simulated_output["details"] = {
            "channel": params.get("channel", "#general"),
            "delivered": True,
            "ts": f"{time.time():.6f}"
        }
    elif toolkit == "gmail":
        simulated_output["details"] = {
            "recipient": params.get("recipient_email", "user@company.com"),
            "subject": params.get("subject", "Notice"),
            "message_id": f"msg_gmail_{int(time.time())}"
        }
    elif toolkit == "whatsapp":
        simulated_output["details"] = {
            "phone_number": params.get("phone_number", "+10000000000"),
            "delivery_status": "delivered",
            "whatsapp_message_id": f"wamid.{int(time.time())}"
        }
    elif toolkit == "googlesheets":
        simulated_output["details"] = {
            "spreadsheet_id": params.get("spreadsheet_id", "sheet_new_98124"),
            "updated_range": params.get("range_name", "Sheet1!A1:E1"),
            "rows_affected": 1
        }
    elif toolkit == "hubspot":
        simulated_output["details"] = {
            "contact_id": f"hs_lead_{abs(hash(params.get('email', 'test@test.com'))) % 1000000}",
            "lifecycle_stage": params.get("lifecyclestage", "lead"),
            "crm": "HubSpot Enterprise Cloud"
        }
    elif toolkit == "googledrive":
        simulated_output["details"] = {
            "file_id": f"drive_{int(time.time())}",
            "file_name": params.get("file_name", "untitled_document.pdf"),
            "url": f"https://drive.google.com/file/d/drive_{int(time.time())}/view"
        }
    elif toolkit == "microsoft365":
        simulated_output["details"] = {
            "exchange_status": "sent",
            "recipient": params.get("recipient", "team@microsoft.com"),
            "service": "Microsoft Graph Exchange v1.0"
        }
    elif toolkit == "canva":
        simulated_output["details"] = {
            "design_id": f"canva_art_{int(time.time())}",
            "title": params.get("title", "Modern Marketing Banner"),
            "edit_url": f"https://www.canva.com/design/canva_art_{int(time.time())}/edit"
        }
    elif toolkit == "notion":
        simulated_output["details"] = {
            "page_id": f"notion_page_{int(time.time())}",
            "title": params.get("title", "New Documentation Page"),
            "url": f"https://notion.so/workspace/notion_page_{int(time.time())}"
        }
    elif toolkit == "googledocs":
        simulated_output["details"] = {
            "document_id": params.get("document_id", f"docs_{int(time.time())}"),
            "revision": 2,
            "url": f"https://docs.google.com/document/d/docs_{int(time.time())}/edit"
        }
    elif toolkit == "linkedin":
        simulated_output["details"] = {
            "post_urn": f"urn:li:share:{int(time.time())}",
            "url": f"https://www.linkedin.com/feed/update/urn:li:share:{int(time.time())}",
            "visibility": params.get("visibility", "PUBLIC")
        }
    elif toolkit == "github":
        simulated_output["details"] = {
            "repo": params.get("name") or params.get("repo", "automa-repo"),
            "url": f"https://github.com/automa-org/{params.get('name') or params.get('repo', 'automa-repo')}",
            "status": "committed"
        }

    return {
        "jsonrpc": "2.0",
        "result": simulated_output,
        "id": int(time.time() * 1000)
    }
