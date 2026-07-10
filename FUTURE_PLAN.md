# Future Plan for Personal Tasks Bot

This file is a compact memory of the product direction we discussed for later expansion.
It is not implemented now; it is a shared note for future work.

## Current Product

- Personal Telegram bot for tasks and ideas.
- Single-user mode.
- Tasks have:
  - text
  - optional deadline
  - importance
  - status
  - reminders
- Ideas are stored separately from tasks.

## Current UX Direction

- Main entry screen has two sections:
  - `Tasks`
  - `Ideas`
- Keep the interface compact.
- Use buttons for navigation instead of requiring typed commands.
- Task lists should stay readable and not feel overloaded.

## Future Team Version

The future direction we discussed is a lightweight team task assistant for small organizations, especially small nonprofit teams.

### Core Concept

- Not a CRM.
- Not a full Notion replacement.
- Not a heavy project-management system.
- A Telegram-first assistant for:
  - personal tasks
  - shared tasks
  - project tasks
  - reminders
  - quick status updates

### Likely Team Size

- Best fit: 5-7 people.
- Could still work for slightly larger groups, but the product should not try to become a large-company system.

## Access Model

We discussed a 3-level structure:

1. Personal tasks
   - visible only to one user

2. Shared organization tasks
   - visible to the broader team

3. Project tasks
   - visible only to users assigned to that project

### Project Visibility Rule

- A project has its own participant list.
- Only participants of a project can see that project’s tasks.
- If a project has 3 people, only those 3 people see it.

## Future Data Model Idea

If the bot grows into the team version, the likely entities are:

- users
- workspaces or organizations
- projects
- project members
- tasks
- task assignees
- task statuses
- comments or short notes

### Suggested Task Types

- personal
- shared
- project

### Suggested Statuses

- in progress
- done
- blocked
- paused

## Future Features Worth Considering

- tasks grouped by project
- my tasks
- tasks for today
- tasks for the week
- overdue tasks
- project membership and access control
- assign task to a specific person
- daily summary
- quiet hours for reminders
- deadline change flow
- restore completed tasks
- short task notes or blockers
- archive for finished tasks

## Product Differentiation

What should make it different from Notion/Trello:

- lives inside Telegram
- lower friction than opening another app
- better for teams that check Telegram every day
- simple and fast for small teams
- reminders are part of the workflow
- good for organizations that need structure but not a full enterprise system

## Tone And Positioning

Possible positioning for the future team version:

- Telegram task assistant for small teams
- lightweight team task tracker
- simple coordination tool for nonprofits and small teams

## Notes For Later

- Keep the first version simple.
- Do not expand into CRM territory unless there is a real need.
- Build access control from the start if the team version is implemented.
- Separate:
  - personal tasks
  - organization-wide tasks
  - project tasks

