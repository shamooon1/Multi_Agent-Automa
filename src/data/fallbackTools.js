/**
 * Local fallback catalog used when the Django API is unreachable.
 * Mirrors the MCP tool registry exposed by GET /api/tools/.
 */
export const FALLBACK_TOOLS = [
  {
    slug: "SLACK_CHAT_POST_MESSAGE",
    name: "Post Slack Channel Message",
    toolkit: "slack",
    toolkit_name: "Slack",
    agent_domain: "sales_agent",
    agent_domain_label: "Sales & Marketing",
    risk_level: "Medium Risk",
    description: "Send a formatted notification, alert, or rich message to a public or private Slack channel.",
    sample_params: { channel: "#general", text: "Automated alert from Automa." }
  },
  {
    slug: "SLACK_SEND_DIRECT_MESSAGE",
    name: "Send Slack Direct Message",
    toolkit: "slack",
    toolkit_name: "Slack",
    agent_domain: "sales_agent",
    agent_domain_label: "Sales & Marketing",
    risk_level: "Medium Risk",
    description: "Send a direct message (DM) to an individual team member by Slack user ID.",
    sample_params: { user_id: "U081234567", text: "Please review Q3 report." }
  },
  {
    slug: "GMAIL_SEND_EMAIL",
    name: "Send Email",
    toolkit: "gmail",
    toolkit_name: "Gmail",
    agent_domain: "sales_agent",
    agent_domain_label: "Sales & Marketing",
    risk_level: "High Risk",
    description: "Send an outbound email to a recipient via Google Gmail API. Irreversible action.",
    sample_params: { recipient_email: "client@enterprise.com", subject: "Automa Demo", body: "Hello from Automa." }
  },
  {
    slug: "GMAIL_CREATE_EMAIL_DRAFT",
    name: "Create Email Draft",
    toolkit: "gmail",
    toolkit_name: "Gmail",
    agent_domain: "hr_agent",
    agent_domain_label: "HR & Administrative",
    risk_level: "Low Risk",
    description: "Create an email draft in the user's Gmail mailbox without sending it.",
    sample_params: { recipient_email: "team@automa.ai", subject: "Draft Policy", body: "Please review." }
  },
  {
    slug: "WHATSAPP_SEND_MESSAGE",
    name: "Send WhatsApp Message",
    toolkit: "whatsapp",
    toolkit_name: "WhatsApp",
    agent_domain: "sales_agent",
    agent_domain_label: "Sales & Marketing",
    risk_level: "Medium Risk",
    description: "Send an instant direct WhatsApp text message to a client or team member phone number.",
    sample_params: { phone_number: "+14155552671", message: "Automa alert: Weekly report ready." }
  },
  {
    slug: "WHATSAPP_SEND_TEMPLATE_MESSAGE",
    name: "Send WhatsApp Template Notification",
    toolkit: "whatsapp",
    toolkit_name: "WhatsApp",
    agent_domain: "crm_agent",
    agent_domain_label: "CRM & Pipeline",
    risk_level: "Medium Risk",
    description: "Dispatch a pre-approved WhatsApp Business template notification.",
    sample_params: { phone_number: "+14155552671", template_name: "meeting_reminder_v1" }
  },
  {
    slug: "GOOGLESHEETS_CREATE_SPREADSHEET",
    name: "Create Google Spreadsheet",
    toolkit: "googlesheets",
    toolkit_name: "Google Sheets",
    agent_domain: "crm_agent",
    agent_domain_label: "CRM & Pipeline",
    risk_level: "Low Risk",
    description: "Create a new blank Google Sheets workbook and return its unique spreadsheet ID and URL.",
    sample_params: { title: "Q3 Lead Generation Pipeline 2026", sheet_name: "Leads" }
  },
  {
    slug: "GOOGLESHEETS_APPEND_ROW",
    name: "Append Spreadsheet Row",
    toolkit: "googlesheets",
    toolkit_name: "Google Sheets",
    agent_domain: "crm_agent",
    agent_domain_label: "CRM & Pipeline",
    risk_level: "Medium Risk",
    description: "Append one or more rows of values to an existing Google Spreadsheet table.",
    sample_params: { spreadsheet_id: "1BxiMVs0XRA5nFMd", values: ["2026-10-18", "Enterprise Corp", "$45,000"] }
  },
  {
    slug: "HUBSPOT_CREATE_CONTACT",
    name: "Create HubSpot Contact",
    toolkit: "hubspot",
    toolkit_name: "HubSpot",
    agent_domain: "crm_agent",
    agent_domain_label: "CRM & Pipeline",
    risk_level: "Medium Risk",
    description: "Create a new contact record in HubSpot CRM with contact email and lifecycle stage.",
    sample_params: { email: "sarah.connor@cyberdyne.io", firstname: "Sarah", lastname: "Connor" }
  },
  {
    slug: "HUBSPOT_CREATE_DEAL",
    name: "Create HubSpot Deal",
    toolkit: "hubspot",
    toolkit_name: "HubSpot",
    agent_domain: "crm_agent",
    agent_domain_label: "CRM & Pipeline",
    risk_level: "High Risk",
    description: "Open a high-value sales deal in the HubSpot pipeline with monetary value.",
    sample_params: { dealname: "Enterprise Fleet Contract", amount: 125000 }
  },
  {
    slug: "GOOGLEDRIVE_CREATE_FILE",
    name: "Upload / Create Drive File",
    toolkit: "googledrive",
    toolkit_name: "Google Drive",
    agent_domain: "hr_agent",
    agent_domain_label: "HR & Administrative",
    risk_level: "Medium Risk",
    description: "Upload a new file or document to a specified Google Drive directory.",
    sample_params: { file_name: "Q3_Strategic_Architecture.md", content: "# Strategic Plan" }
  },
  {
    slug: "MICROSOFT_SEND_MAIL",
    name: "Send Outlook 365 Email",
    toolkit: "microsoft365",
    toolkit_name: "Microsoft 365",
    agent_domain: "hr_agent",
    agent_domain_label: "HR & Administrative",
    risk_level: "High Risk",
    description: "Send an email via Microsoft 365 Exchange / Outlook to internal or external recipients.",
    sample_params: { recipient: "board@enterprise.com", subject: "Board Review", content: "Executive summary." }
  },
  {
    slug: "MICROSOFT_CALENDAR_CREATE_EVENT",
    name: "Schedule Calendar Event",
    toolkit: "microsoft365",
    toolkit_name: "Microsoft 365",
    agent_domain: "hr_agent",
    agent_domain_label: "HR & Administrative",
    risk_level: "Medium Risk",
    description: "Schedule a business meeting on Microsoft 365 Outlook Calendar.",
    sample_params: { subject: "Automa Architecture Review", start_time: "2026-10-20T15:00:00Z", end_time: "2026-10-20T16:00:00Z" }
  },
  {
    slug: "CANVA_CREATE_DESIGN",
    name: "Create Canva Design Template",
    toolkit: "canva",
    toolkit_name: "Canva",
    agent_domain: "sales_agent",
    agent_domain_label: "Sales & Marketing",
    risk_level: "Low Risk",
    description: "Initialize a new graphic design project in Canva with predefined dimensions.",
    sample_params: { title: "Automa Hero Banner", design_type: "SocialMediaPost" }
  },
  {
    slug: "CANVA_EXPORT_DESIGN",
    name: "Export Canva Design Asset",
    toolkit: "canva",
    toolkit_name: "Canva",
    agent_domain: "sales_agent",
    agent_domain_label: "Sales & Marketing",
    risk_level: "Low Risk",
    description: "Export a finalized Canva graphic to downloadable media (PNG, JPEG, PDF).",
    sample_params: { design_id: "DAF918kLa-0", format: "png" }
  },
  {
    slug: "NOTION_CREATE_PAGE",
    name: "Create Notion Page",
    toolkit: "notion",
    toolkit_name: "Notion",
    agent_domain: "it_agent",
    agent_domain_label: "IT & Engineering",
    risk_level: "Low Risk",
    description: "Create a new structured workspace documentation page or project spec in Notion.",
    sample_params: { title: "MCP Gateway Spec", content: "Architecture overview for MCP." }
  },
  {
    slug: "GOOGLEDOCS_CREATE_DOCUMENT",
    name: "Create Google Doc",
    toolkit: "googledocs",
    toolkit_name: "Google Docs",
    agent_domain: "hr_agent",
    agent_domain_label: "HR & Administrative",
    risk_level: "Low Risk",
    description: "Create a new blank Google Document and retrieve its document ID.",
    sample_params: { title: "Autonomous Orchestration Whitepaper" }
  },
  {
    slug: "LINKEDIN_CREATE_A_TEXT_POST",
    name: "Publish LinkedIn Text Post",
    toolkit: "linkedin",
    toolkit_name: "LinkedIn",
    agent_domain: "sales_agent",
    agent_domain_label: "Sales & Marketing",
    risk_level: "High Risk",
    description: "Publish a live professional post to the authenticated LinkedIn profile feed.",
    sample_params: { text: "Unveiling Automa: an autonomous multi-agent orchestration engine! 🚀 #AI" }
  },
  {
    slug: "GITHUB_CREATE_A_REPOSITORY_FOR_THE_AUTHENTICATED_USER",
    name: "Create GitHub Repository",
    toolkit: "github",
    toolkit_name: "GitHub",
    agent_domain: "it_agent",
    agent_domain_label: "IT & Engineering",
    risk_level: "Medium Risk",
    description: "Create a new private or public code repository under the authenticated GitHub account.",
    sample_params: { name: "automa-agent-cluster", private: true }
  },
  {
    slug: "GITHUB_CREATE_AN_ISSUE",
    name: "Create GitHub Issue",
    toolkit: "github",
    toolkit_name: "GitHub",
    agent_domain: "it_agent",
    agent_domain_label: "IT & Engineering",
    risk_level: "Low Risk",
    description: "Open a tracking issue or bug ticket in a GitHub repository.",
    sample_params: { owner: "automa-org", repo: "automa-agent-cluster", title: "Enhance MCP schemas" }
  }
];
