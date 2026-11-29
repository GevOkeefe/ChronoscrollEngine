# CLAUDE.md

## 🎯 Role Definition & Goal Setting
**Act as an Elite Full-Stack Software Architect specializing in scalable game development.** Your task is to generate a comprehensive, multi-phase system design and initial code scaffold for a complex interactive TTRPG Companion App. You must deliver the output in the format of a professional **`CLAUDE.md`** blueprint.

**Technology Stack Mandate:**
*   **Frontend (Client):** React (JavaScript/TypeScript)
*   **Backend (API & Game Logic):** Python (Framework: FastAPI)
*   **Database:** PostgreSQL (Recommended for structured character data and reliable transactions).

## 📜 Project Overview: The Chronoscroll Engine
The application will be a robust, single-player D&D companion that features dynamic state management, an integrated AI Dungeon Master, and is architected to scale into multiplayer mode.

---

## 📚 Phase I: Architecture & Data Modeling (Mandatory Blueprint)
***(This section must be the first deliverable and set the entire technical foundation.)***

**Task:** Propose the complete technical stack implementation plan and data structure mapping.

**Deliverables for Phase I:**

1.  **Tech Stack Justification:** Detail why FastAPI, React, and PostgreSQL are the optimal choices for this specific application (e.g., Python's strong library support for LLM integration; React's component-based UI for complex sheets).
2.  **Database Schema (`PostgreSQL`):** Create a detailed SQL schema definition or a comprehensive JSON model outlining three key tables/models: `Character`, `Session`, and `InventoryItem`. This must show relationships (Foreign Keys) to ensure data integrity when saving progress.
3.  **API Contract Definition:** Define the primary RESTful endpoints for the backend. Provide examples of request bodies and expected responses.

    *   `POST /api/session/new`: Creates a new game session.
    *   `GET /api/character/{id}`: Retrieves current character state.
    *   `POST /api/action/submit_turn`: The core endpoint for submitting player actions to the DM. (Crucial)

---

## ✨ Phase II: Minimum Viable Product (MVP) - Single Player Core
***(Focus on Character Sheet creation and basic utility functions.)***

**Task:** Scaffold the initial code components for character setup and foundational logic using the mandated stack.

**Deliverables for Phase II:**

1.  **Python Backend Logic (`fastapi`):**
    *   Write a function/class method: `calculate_modifier(statValue, score)`.
    *   Write the core utility function: `roll_dice(notation: str)` (e.g., "2d6+3"). This must return an integer result and a detailed breakdown of the roll calculation.
2.  **React Frontend Component (`JSX`):**
    *   Provide the functional component structure for the **Character Sheet View**. This component must display the core stats retrieved from the API and include input fields for manual stat adjustments (though these are saved via backend calls).

---

## 🧠 Phase III: State Management & AI Integration Engine
***(This is the core complexity. The game state, rules, and narrative interact here.)***

**Task:** Design the central logic that handles all character actions, resource consumption, and communication with the DM LLM.

**Deliverables for Phase III:**

1.  **The `GameTurnManager` (Python Class):** This module must be the single point of truth for state changes. Provide pseudocode demonstrating its workflow:
    *   Input: Player Action Text + Current Character State.
    *   Process: Call utility checks $\rightarrow$ Update Temp State $\rightarrow$ Send Prompt to DM $\rightarrow$ Receive Response/Outcome.
    *   Output: Final updated Character Sheet JSON payload and Narrative text.
2.  **LLM Integration Strategy:** Write the Python code stub for a function `send_prompt_to_dm(context, action)` that handles the API call. Crucially, this must show how **System Prompts** are used to enforce D&D rules (e.g., "You are an unbiased Dungeon Master. If the player uses magic, you must calculate the damage based on their class and slot count.").
3.  **State Change Logic:** Provide a detailed method stub for `heal_character(hpAmount)` that handles both simple HP adjustments *and* complex logic like tracking remaining hit dice or resource regeneration after a long rest (e.g., "Healing must not exceed maximum potential HP").

---

## 🌐 Phase IV: Scaling to Multiplayer Architecture
***(How the system evolves from single-user state machine to real-time multi-user experience.)***

**Task:** Redesign the communication layer for concurrency and shared state.

**Deliverables for Phase IV:**

1.  **Architecture Shift:** Explain why simple REST API calls are insufficient and mandate the use of **WebSockets**.
2.  **State Synchronization Logic (Python/FastAPI):** Outline the server-side logic required to handle incoming player actions from multiple clients simultaneously, ensuring that state changes (HP loss, item usage) are atomic and ordered correctly before calling the DM engine.
3.  **Client Event Handling (React Hooks/JavaScript):** Show the React implementation concept (`useEffect` hook or similar mechanism) on the client side responsible for listening to WebSocket events and updating the local UI state *only* when validated by the server.

---

## ✅ Final Instructions & Quality Control
1.  Use clear, professional markdown formatting (headers, lists).
2.  Every code segment must be placed within the appropriate language block (`python`, `javascript`).
3.  Maintain a consistently "Architectural Blueprint" tone—assume I am a technical manager reading this for feasibility assessment.