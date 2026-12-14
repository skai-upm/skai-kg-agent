# app-branding Specification

## Purpose
Gives the platform its own identity as BeA Knowledge Graph Agent, and keeps a visible credit to the SKAI Research Group (UPM) that builds it.

## Requirements

### Requirement: Product name
The interface SHALL present the platform as "BeA Knowledge Graph Agent". This includes the browser tab title, which SHALL NOT carry another organisation's name before the product name.

#### Scenario: Tab title
- **WHEN** any page of the platform is open in a browser
- **THEN** the tab title is "BeA Knowledge Graph Agent"

### Requirement: Product logo in the header
Every page of the signed-in workspace (chat, usage and admin pages) SHALL show the BeA Knowledge Graph Agent logo (mark and name) at the start of the header, linking to the chat home. The header SHALL NOT show the SKAI Research Group logo.

#### Scenario: Header after sign-in
- **WHEN** a signed-in user opens any page
- **THEN** the header starts with the BeA Knowledge Graph Agent logo
- **AND** the header contains no SKAI Research Group logo

#### Scenario: Logo goes home
- **WHEN** the user activates the header logo from any page
- **THEN** the chat home opens

#### Scenario: Logo is named for assistive technology
- **WHEN** a screen reader reaches the header logo
- **THEN** it is announced as "BeA Knowledge Graph Agent" and as a link to the home page

### Requirement: SKAI credit in the signed-in footer
Every page of the signed-in workspace SHALL end with a footer showing the SKAI Research Group logo and the credit "SKAI Research Group · ETSI Sistemas Informáticos · Universidad Politécnica de Madrid", linking to https://skai.etsisi.upm.es/ in a new tab. The footer SHALL NOT reduce the space the chat needs to work.

#### Scenario: Footer on a signed-in page
- **WHEN** a signed-in user opens the chat, their usage page or any admin page
- **THEN** the page ends with the SKAI Research Group logo and the credit line
- **AND** the credit links to https://skai.etsisi.upm.es/ and opens in a new tab

#### Scenario: Chat stays usable with the footer
- **WHEN** a long conversation is open in the chat
- **THEN** the footer stays visible below the chat
- **AND** the conversation scrolls inside its own area while the message box stays in view

### Requirement: Stand-alone account pages identity
The sign-in page and the forced password-change page, which stand outside the workspace, SHALL lead with the BeA Knowledge Graph Agent logo and SHALL show the SKAI Research Group credit as a text line linking to the group's website, instead of the workspace footer.

#### Scenario: Signed-out visitor
- **WHEN** a visitor opens the sign-in page
- **THEN** the BeA Knowledge Graph Agent logo is shown above the sign-in form
- **AND** a SKAI Research Group credit line links to https://skai.etsisi.upm.es/

#### Scenario: Forced password change
- **WHEN** a user who must choose a new password signs in
- **THEN** the password-change page shows the BeA Knowledge Graph Agent logo and the SKAI credit line

### Requirement: Product icon
The browser tab icon, the home-screen icon and the empty-chat illustration SHALL use the BeA Knowledge Graph Agent mark.

#### Scenario: Empty chat
- **WHEN** a signed-in user opens a chat with no messages
- **THEN** the empty state shows the BeA Knowledge Graph Agent mark

#### Scenario: Tab icon
- **WHEN** any page of the platform is open in a browser
- **THEN** the tab icon is the BeA Knowledge Graph Agent mark

### Requirement: SKAI visual style
The interface SHALL use the SKAI Research Group palette (navy `#10508f`, blue `#1f80bd`, cyan `#43b5e2`, pale background `#f2f9fd`) and the Helvetica Neue / Arial font. Accent elements (primary buttons, links, the active navigation item, focus outlines) SHALL use these colours in the light scheme, and the cyan accent on a navy background in the dark scheme.

#### Scenario: Light scheme
- **WHEN** a signed-in user opens the chat with a light colour scheme
- **THEN** the page background is the pale SKAI blue, primary buttons are SKAI blue, and a navy-to-cyan line runs under the header

#### Scenario: Dark scheme accents
- **WHEN** the browser uses a dark colour scheme
- **THEN** the background is dark navy and accents use the SKAI cyan

### Requirement: Readable in light and dark themes
The BeA logo and the SKAI footer SHALL stay legible in both the light and the dark colour scheme.

#### Scenario: Dark scheme
- **WHEN** the browser uses a dark colour scheme
- **THEN** the BeA name in the header is drawn in the light text colour
- **AND** the SKAI logo in the footer sits on a light background so its grey and navy lettering remain visible
