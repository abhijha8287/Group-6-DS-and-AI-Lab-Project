# Relay design system

## Scene and theme

A small-business operator configures an assistant at a desk in daylight, between customer requests. A light interface keeps forms and business information readable without looking like a research console.

## Color strategy

Restrained. White content, cool neutral navigation, one blue accent for actions and selection. The palette seed hue is 230°. Status is always reinforced with text or shape.

| Role | Value |
|---|---|
| Background | `oklch(1 0 0)` |
| Surface | `oklch(0.978 0.003 230)` |
| Ink | `oklch(0.25 0.018 230)` |
| Muted text | `oklch(0.48 0.019 230)` |
| Primary | `oklch(0.46 0.105 230)` |
| Primary hover | `oklch(0.395 0.095 230)` |
| Primary soft | `oklch(0.956 0.023 230)` |
| Success | `oklch(0.43 0.09 162)` |
| Danger | `oklch(0.46 0.17 25)` |

## Typography

System sans-serif; no remote font request. Compact fixed scale for navigation, labels and forms. 28px page heading; 13px form content; supporting captions smaller. Heading tracking stays at or above -0.04em.

## Layout and components

- Persistent 228px workspace sidebar, collapsing behind a button on narrow screens.
- Form editor and sticky test panel; stacked on tablet/mobile.
- One border per panel, no decorative shadows. 5–11px corner radii.
- Radio-based engine choice, standard selects, labelled form fields.
- Native modal dialog for connection instructions, Escape support and browser focus containment.
- Real empty states and configuration readiness, not invented calls or metrics.
- LiveKit owns microphone/remote audio rendering; the idle waveform is static and not presented as live telemetry.

## Motion and accessibility

150–200ms state transitions; no ornamental page-load animation. Reduced-motion overrides. Focus outlines and skip navigation. Draft save and paid-call consent are explicit. No microphone connection until the user starts a configured call.

## Scope

This captures the implemented local workspace. It is not a production SaaS security or accessibility certification.
