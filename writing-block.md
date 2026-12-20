# AI USAGE LOG – DECEPTION CHALLENGE

## 1. AI Tools Used

### Google Gemini 3.5 Flash Lite

- **Model:** `gemini-3.5-flash-lite`
- **Provider:** Google
- **Integration:** Gemini API
- **Authentication:** API key configured through backend environment variables.

Used for:

- AI-powered insurance claim analysis.
- Extracting structured information from claim descriptions.
- Identifying inconsistencies and suspicious indicators.
- Supporting evidence analysis.
- Generating explanations for claim findings.

The API key is stored securely in backend environment variables and is not included in the source code or this document.

---

## 2. Representative Development Prompts

### A. Project Planning

1. Design an AI-powered insurance claim verification system that identifies suspicious claims using claim information and supporting evidence.
2. Suggest a multi-agent architecture for claim extraction, evidence verification, deception detection, and explanation.
3. Recommend how AI analysis can work alongside deterministic business rules.

### B. Backend Development

1. Help develop FastAPI endpoints for claim analysis, case management, simulation, and audit logging.
2. Suggest database structures for customers, transactions, policies, decisions, and audit records.
3. Integrate Google Gemini 3.5 Flash Lite using the Gemini API.
4. Implement API error handling and fallback mechanisms.

### C. Multi-Agent AI Development

1. Design a Claim Extraction Agent to extract structured claim information.
2. Design an Evidence Verification Agent to compare submitted evidence with available records.
3. Design a Deception Signal Agent to identify inconsistencies and suspicious patterns.
4. Design an Explanation Agent to generate understandable analysis results.

### D. Decision Engine

1. Combine AI agent findings with deterministic business rules.
2. Design transparent decision outcomes for insurance claims.
3. Generate explanations for why claims are approved, flagged, or escalated.
4. Maintain an audit trail of analysis and decisions.

### E. Frontend Development

1. Design a modern dashboard for insurance claim analysis.
2. Display AI findings, evidence verification, risk indicators, and decision explanations.
3. Integrate the React frontend with FastAPI backend APIs.

### F. Testing and Debugging

1. Identify and resolve backend API integration issues.
2. Suggest test cases for claim analysis and evidence verification.
3. Troubleshoot frontend-to-backend communication.
4. Validate AI fallback handling and decision outcomes.

### G. Deployment

1. Guide deployment of the FastAPI backend using Render.
2. Guide deployment of the React frontend using Vercel.
3. Configure production API URLs and environment variables.
4. Troubleshoot CORS and backend connectivity issues.

---

## 3. Human Contribution

AI tools supported development, but implementation and validation involved human review.

Activities included:

- Reviewing and adapting AI-generated suggestions.
- Implementing and integrating application components.
- Configuring the Gemini API.
- Testing application workflows and API connectivity.
- Verifying deployment and application functionality.

---

## 4. Responsible AI Practices

- AI outputs are treated as decision-support signals.
- Deterministic business rules complement AI analysis.
- Explanations improve decision transparency.
- Audit logs support traceability.
- Suspicious indicators are not automatically treated as proof of fraud.
- API credentials are kept private and are not shared in public files.

**Project:** DECEPTION CHALLENGE

**Frontend:** React / Vite

**Backend:** FastAPI

**Database:** SQLite

**AI Model:** Google Gemini 3.5 Flash Lite

