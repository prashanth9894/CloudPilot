# Design system

Browser captures from the local preview include the [landing page](screenshots/landing.png), [dashboard](screenshots/dashboard.png) [mobile dark theme](screenshots/mobile-dark.png) and [account screen](screenshots/account.png).

The original CloudPilot mark combines two white ascending chevrons on a cobalt tile. The homepage uses the same geometry in a layered deployment illustration. Artwork is SVG. Geist Variable is bundled locally.

Use the semantic variables in `apps/web/src/app/globals.css` for background, foreground, muted text, surfaces, borders, primary, success and failure. The default theme is light. The persisted dark theme changes the palette while preserving hierarchy. Use a 4 px spacing unit, 8 px control radii, 16 px panel radii, 14 px body controls and compact tabular labels. Use Lucide for action icons. Prefer one primary action per context.

The shadcn/ui configuration maps to `src/components/ui`. Compose the local Button with Slot and variants. Use Radix Dialog for focus trapping, Escape and labeled headings. Provide visible keyboard focus, accessible names and text for every status. Offer inline recovery and announcements for errors, loading and changes. Toast messages are supplemental.

At 900 px and below the sidebar becomes a navigation dialog. Tables scroll internally. Verify small layouts, both themes and keyboard navigation. New forms should combine React Hook Form with Zod and server validation. Ask for confirmation before destructive changes. The account screen asks for confirmation before linking, disconnection and remote session revocation.
