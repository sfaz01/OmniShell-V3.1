# OmniShell v3

OmniShell is a self-healing, distribution-agnostic AI terminal assistant for Linux. It combines the power of Large Language Models (LLMs) with native system management to provide an intelligent, interactive command-line experience.

## Overview

Designed for system administrators and power users, OmniShell translates natural language into actionable shell commands. What sets OmniShell apart is its closed-loop self-healing mechanism: when a command fails, OmniShell automatically analyzes standard error output, cross-references it with system context, and proposes a fix.

## Key Features

- **Self-Healing Loop**: Automatically diagnoses and suggests fixes for failed commands using contextual error analysis.
- **Distribution Agnostic**: Dynamically detects the host Linux environment (e.g., apt, pacman, dnf, zypper) and adapts its commands accordingly.
- **Safety Modes**: Features three operational modes (Newbie, Pro, and God Mode) to enforce strict security constraints and prevent destructive system operations.
- **Integrated Web Dashboard**: Includes a modern, glassmorphic React frontend and a Streamlit analytics dashboard to visualize command history, success rates, and system state.

## Architecture

OmniShell is built with a dual-stack architecture:
1. **Core CLI**: A Python backend utilizing LangChain for LLM orchestration and Rich for advanced terminal rendering.
2. **Web Frontend**: A highly optimized React application built with Vite, Tailwind CSS, and GSAP for fluid micro-interactions and data presentation.

## Installation

### Prerequisites
- Python 3.10 or higher
- Node.js 18 or higher (for the web frontend)

### CLI Setup
```bash
git clone https://github.com/sfaz01/OmniShell-V3.1.git
cd OmniShell-V3.1
pip install -e .
```

### Web Frontend Setup
```bash
npm install
npm run dev
```

## Usage

Start the interactive terminal interface:
```bash
omni
```

Execute a single prompt:
```bash
omni "update my system and clean package cache"
```

Launch the web dashboard:
```bash
omni web
```

## License

This project is licensed under the MIT License.
