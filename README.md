# SteadyAI 🥗🏃

### AI-Native Preventive Health, Nutrition & Community Coaching Platform

**SteadyAI** is an AI-assisted community health and habit-formation platform designed for sustainable preventive wellness, personalized nutrition tracking, and peer accountability.

The platform bridges the gap between solitary calorie counters and expensive personal coaches by uniting members in small accountability pods around structured 30-day challenges, powered by contextual AI micro-education, automated multimodal meal vision, and certified coach triage.

---

## ✨ Key Features

- **Accountability Pods:** Automated placement into supportive 4–6 member peer cohorts to sustain long-term consistency.
- **Multimodal AI Nutrition Vision:** Snap a photo or describe a meal to get instant, accurate macro estimations and positive feedback via Gemini 2.0 Flash & OpenAI.
- **30-Day Consistency Cohorts:** Low-friction daily micro-task check-ins (`Completed`, `Partial`, `Skipped`) with zero punitive streaks or guilt.
- **Interactive AI Health Coach:** Context-aware chat assistant providing evidence-based nutrition and exercise guidance.
- **Certified Coach Triage Dashboard:** High-efficiency review queue for certified coaches to inspect member progress and dispatch feedback.
- **Workout & Activity Tracking:** Track workouts, exercise sets, and metrics with rich media assets and activity ingestion.
- **Model Context Protocol (MCP):** Privacy-first standardized data layer serving sanitized health context without exposing raw PII.
- **Trust-First Wellness Store:** Curated health catalog with transparent scientific citations and contraindication warnings.

---

## 🛠️ Technology Stack

| Layer | Technology | Purpose |
| :--- | :--- | :--- |
| **Frontend Web** | [Next.js 15](https://nextjs.org/) & [React 19](https://react.dev/) | High-performance responsive web portal with Tailwind CSS |
| **Frontend Mobile** | [React Native](https://reactnative.dev/) & [Expo 57](https://expo.dev/) | Cross-platform mobile app (iOS, Android, and Web preview) |
| **Backend API** | [Fastify 5.x](https://fastify.dev/) & [TypeScript](https://www.typescriptlang.org/) | High-throughput asynchronous REST API & MCP server |
| **Database & ORM** | [Neon](https://neon.tech/) PostgreSQL 16 & [Prisma 6](https://www.prisma.io/) | Serverless PostgreSQL with connection pooling & 32 type-safe models |
| **AI / Multimodal** | [Google Gemini 2.0 Flash](https://ai.google.dev/) & [OpenAI](https://openai.com/) | Multimodal meal vision, habit coaching & contextual education |
| **Protocol** | [Model Context Protocol (MCP)](https://modelcontextprotocol.io/) | Standardized agentic context federation and tool calling |
| **Hosting & Cloud** | [Vercel](https://vercel.com/) (Web) + [Render](https://render.com/) (API) + [Neon](https://neon.tech/) (DB) | Scalable, modern serverless cloud deployment |

---

## 🏗️ System Architecture

```text
                     ┌─────────────────────────────────────────┐
                     │          Clients & Presentation         │
                     ├───────────────────┬─────────────────────┤
                     │   Next.js 15 Web  │  Expo Mobile App    │
                     │  (Hosted: Vercel) │  (iOS / Android)    │
                     └─────────┬─────────┴──────────┬──────────┘
                               │                    │
                               │ HTTPS / JSON       │ HTTPS / JSON
                               ▼                    ▼
                     ┌─────────────────────────────────────────┐
                     │       SteadyAI Fastify API Engine       │
                     │         (Hosted: Render Cloud)          │
                     ├─────────────────────────────────────────┤
                     │ • /api/auth       • /api/member         │
                     │ • /api/coach      • /api/assistant      │
                     │ • /api/nutrition  • /api/workouts       │
                     │ • /api/challenges • /api/health         │
                     │ • /api/mcp        • /api/store          │
                     └─────────┬───────────────────┬───────────┘
                               │                   │
                  Prisma ORM   │                   │ LLM SDK / Vision
            (Pooled PgBouncer) │                   │
                               ▼                   ▼
    ┌──────────────────────────────┐   ┌───────────────────────────┐
    │       Neon PostgreSQL        │   │    AI Multimodal APIs     │
    │    (Serverless Database)     │   │ • Google Gemini 2.0 Flash │
    │    32 Relational Models      │   │ • OpenAI GPT-4o-mini      │
    └──────────────────────────────┘   └───────────────────────────┘
```

---

## 🚀 Cloud Deployment (Vercel + Render + Neon)

SteadyAI is architected for seamless multi-cloud production deployment:
- **Database:** [Neon](https://neon.tech/) (Serverless Postgres)
- **Backend API:** [Render](https://render.com/) (Fastify Node.js Web Service)
- **Frontend Web:** [Vercel](https://vercel.com/) (Next.js 15 Web Application)

---

### Step 1: Set Up Database on Neon

1. Sign up / Log in to [Neon Console](https://console.neon.tech).
2. Click **Create Project**, name it `steadyai`, and select PostgreSQL 16.
3. In the Neon Dashboard, go to **Connection Details**:
   - Enable **Connection Pooling** (PgBouncer).
   - Copy the **Pooled connection string** (contains `-pooler`):
     ```text
     postgresql://<user>:<password>@ep-<project-id>-pooler.<region>.aws.neon.tech/steadyai?sslmode=require
     ```
   - Copy the **Direct connection string** (without `-pooler`):
     ```text
     postgresql://<user>:<password>@ep-<project-id>.<region>.aws.neon.tech/steadyai?sslmode=require
     ```
4. Run migrations from your terminal to initialize all 32 models:
   ```bash
   # Set temporary env vars in your terminal
   export DATABASE_URL="<your-neon-pooled-url>"
   export DIRECT_URL="<your-neon-direct-url>"

   # Push schema to Neon
   npx prisma db push
   # Or deploy migrations
   npx prisma migrate deploy
   ```
5. *(Optional)* Seed initial store and exercise data:
   ```bash
   npm run seed:store
   ```

---

### Step 2: Deploy Backend API on Render

You can deploy the Fastify backend on Render using the included `render.yaml` Blueprint or manually as a Web Service.

#### Option A: 1-Click Blueprint Deploy (Recommended)
1. Push your repository to GitHub.
2. In [Render Dashboard](https://dashboard.render.com), click **New +** → **Blueprint**.
3. Select your GitHub repository. Render reads [`render.yaml`](./render.yaml) automatically.
4. Supply your secret environment variables when prompted (`DATABASE_URL`, `DIRECT_URL`, `GEMINI_API_KEY`, etc.).
5. Click **Apply**.

#### Option B: Manual Web Service Setup
1. In Render Dashboard, click **New +** → **Web Service**.
2. Connect your GitHub repository.
3. Configure the service settings:
   - **Name:** `steadyai-backend`
   - **Runtime:** `Node`
   - **Build Command:** `npm install && npx prisma generate && npm run build`
   - **Start Command:** `npm start`
   - **Health Check Path:** `/api/health`
4. In the **Environment Variables** section, add:
   | Key | Value | Notes |
   | :--- | :--- | :--- |
   | `NODE_ENV` | `production` | Production environment |
   | `PORT` | `10000` | Render standard port |
   | `HOST` | `0.0.0.0` | Bind to all interfaces |
   | `DATABASE_URL` | `<neon-pooled-url>` | Neon pooled connection string |
   | `DIRECT_URL` | `<neon-direct-url>` | Neon direct connection string |
   | `JWT_SECRET` | `<secure-random-string>` | Min 32 characters |
   | `GEMINI_API_KEY` | `<your-gemini-key>` | Multimodal meal vision |
   | `LLM_PROVIDER` | `gemini` | Primary AI provider |
   | `NUTRITION_AI_PROVIDER` | `gemini` | Vision provider |
   | `PUBLIC_BASE_URL` | `https://steadyai-backend.onrender.com` | Your Render URL |
5. Click **Create Web Service**. Once deployed, copy your Render service URL (e.g., `https://steadyai-backend.onrender.com`).

---

### Step 3: Deploy Frontend Web on Vercel

1. Log in to [Vercel](https://vercel.com) and click **Add New...** → **Project**.
2. Import your SteadyAI repository.
3. In **Configure Project**:
   - **Framework Preset:** `Next.js`
   - **Root Directory:** Click `Edit` and select `frontend/web`.
   - **Build Command:** `next build` (or leave default)
   - **Output Directory:** `.next` (default)
4. In the **Environment Variables** section, add:
   | Key | Value | Description |
   | :--- | :--- | :--- |
   | `NEXT_PUBLIC_API_BASE_URL` | `https://steadyai-backend.onrender.com` | Render Backend URL |
   | `STEADY_API_BASE_URL` | `https://steadyai-backend.onrender.com` | Server-side rewrite URL |
   | `NEXT_PUBLIC_GOOGLE_CLIENT_ID` | `<your-google-oauth-client-id>` | *(Optional)* Google OAuth |
5. Click **Deploy**. Vercel will build and assign a production URL (e.g., `https://steadyai.vercel.app`).

---

### Step 4: Configure Mobile App (Expo)

To connect the mobile app to your live production cloud backend:
1. Navigate to `frontend/mobile/`.
2. Create or update `.env.local`:
   ```env
   EXPO_PUBLIC_API_BASE_URL=https://steadyai-backend.onrender.com
   ```
3. Start Expo:
   ```bash
   cd frontend/mobile
   npm install
   npx expo start
   ```

---

## 💻 Local Development Setup

### 1. Prerequisites
- **Node.js** (v20+ recommended)
- **npm** or **pnpm**
- **Docker Desktop** (optional, for local PostgreSQL)

### 2. Backend Setup
```bash
# 1. Install root backend dependencies
npm install

# 2. Configure local environment variables
cp .env.production.example .env

# 3. Generate Prisma client
npx prisma generate

# 4. Start local database (via Docker or local Postgres)
docker run -d --name steadyai-postgres -p 5435:5432 -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=steadyai postgres:16-alpine

# 5. Apply migrations & start server
npx prisma migrate dev
npm run dev
# Backend runs at http://localhost:3000
```

### 3. Web Frontend Setup
```bash
cd frontend/web
npm install
npm run dev
# Web Portal runs at http://localhost:3001
```

### 4. Mobile App Setup
```bash
cd frontend/mobile
npm install
npx expo start
# Press 'w' for web preview, or scan QR code with Expo Go on iOS/Android
```

---

## 📂 Project Structure

```text
SteadyAI/
├── frontend/
│   ├── web/                  # Next.js 15 Web Portal (Vercel deployment)
│   │   ├── src/app/          # App router pages (dashboard, meals, coach, habits)
│   │   ├── next.config.ts    # Next.js config with API rewrites & Vercel optimizations
│   │   ├── vercel.json       # Vercel configuration
│   │   └── package.json
│   ├── mobile/               # React Native / Expo App (iOS & Android)
│   │   ├── src/app/          # Expo router screens
│   │   └── package.json
│   └── android/              # Native Android shell
├── prisma/
│   ├── schema.prisma         # 32 PostgreSQL models (Users, Pods, Meals, Workouts)
│   └── migrations/           # Database migration history
├── refactoragent/            # Autonomous agent framework & speech tooling
├── src/                      # Fastify backend application (Render deployment)
│   ├── agents/               # Meal planning, habit coaching, community agents
│   ├── config/               # App configuration & environment loader
│   ├── db/                   # Prisma database client instance
│   ├── mcp/                  # Model Context Protocol tools & services
│   ├── middleware/           # JWT authentication & RBAC middleware
│   ├── routes/               # API routes (auth, coach, nutrition, workouts, etc.)
│   ├── scripts/              # Seed scripts (store, exercise media, meal templates)
│   ├── services/             # Nutrition AI vision, LLM adapters, ingestion
│   ├── app.ts                # Fastify application factory
│   └── server.ts             # Server entrypoint
├── .env.neon.example         # Template for Neon & Render production deployment
├── docker-compose.yml        # Local multi-service orchestration
├── Dockerfile.backend        # Container specification for backend API
├── Dockerfile.web            # Container specification for web portal
├── render.yaml               # Render Cloud Blueprint for 1-click backend deploy
├── package.json              # Backend dependencies & npm scripts
└── tsconfig.json             # TypeScript compiler configuration
```

---

## 🧪 Testing & Validation

```bash
# Type-check backend TypeScript
npm run typecheck

# Run Model Context Protocol (MCP) tests
npm run test:mcp

# Run coach & agent test suite
npm run test:coach

# Run integration tests
npm run test:integration
```

---

## 🔐 Health & AI Safety

- **Non-Diagnostic:** SteadyAI is designed for lifestyle habit formation and preventive nutrition support. It does not provide medical diagnoses or prescribe medications.
- **Human-in-the-Loop:** Clinical, acute, or ambiguous queries are routed to certified human coaches via dedicated triage review queues.
- **Evidence-Based Guardrails:** Contextual lessons include citations and non-judgmental feedback.
- **Privacy-First Data Architecture:** LLMs and autonomous agents interact through sanitized context abstractions via the Model Context Protocol (MCP).

---

## ⚠️ Disclaimer

This platform is intended for preventive health awareness, habit consistency, and demonstration purposes. It is not a substitute for professional medical advice, clinical diagnosis, or medical treatment. Always consult qualified healthcare professionals for medical conditions.

---

**SteadyAI** • *Preventive Wellness • Community Accountability • Multimodal Nutrition Vision • 30-Day Cohorts*
