## MODIFIED Requirements

### Requirement: Product name
The interface SHALL present the platform as "SKAI Knowledge Graph Agent". This includes the browser tab title, which SHALL NOT carry another organisation's name before the product name.

#### Scenario: Tab title
- **WHEN** any page of the platform is open in a browser
- **THEN** the tab title is "SKAI Knowledge Graph Agent"

#### Scenario: No trace of the former name
- **WHEN** a user goes through the sign-in page, the chat, their usage page and the admin pages
- **THEN** the name "BeA" appears nowhere in the interface

### Requirement: Product logo in the header
Every page of the signed-in workspace (chat, usage and admin pages) SHALL show the SKAI Knowledge Graph Agent logo (mark, "SKAI" wordmark and "Knowledge Graph Agent") at the start of the header, linking to the chat home. The header SHALL NOT show the SKAI Research Group logo image, which belongs to the footer.

#### Scenario: Header after sign-in
- **WHEN** a signed-in user opens any page
- **THEN** the header starts with the SKAI Knowledge Graph Agent logo
- **AND** the header contains no SKAI Research Group logo image

#### Scenario: Logo goes home
- **WHEN** the user activates the header logo from any page
- **THEN** the chat home opens

#### Scenario: Logo is named for assistive technology
- **WHEN** a screen reader reaches the header logo
- **THEN** it is announced as "SKAI Knowledge Graph Agent" and as a link to the home page

### Requirement: Stand-alone account pages identity
The sign-in page and the forced password-change page, which stand outside the workspace, SHALL lead with the SKAI Knowledge Graph Agent logo and SHALL show the SKAI Research Group credit as a text line linking to the group's website, instead of the workspace footer.

#### Scenario: Signed-out visitor
- **WHEN** a visitor opens the sign-in page
- **THEN** the SKAI Knowledge Graph Agent logo is shown above the sign-in form, and the page's main heading is "SKAI Knowledge Graph Agent"
- **AND** a SKAI Research Group credit line links to https://skai.etsisi.upm.es/

#### Scenario: Forced password change
- **WHEN** a user who must choose a new password signs in
- **THEN** the password-change page shows the SKAI Knowledge Graph Agent logo and the SKAI credit line

### Requirement: Product icon
The browser tab icon, the home-screen icon and the empty-chat illustration SHALL use the SKAI Knowledge Graph Agent mark: the SKAI gradient tile with a white "A" made of graph edges and a yellow agent node at its centre.

#### Scenario: Empty chat
- **WHEN** a signed-in user opens a chat with no messages
- **THEN** the empty state shows the SKAI Knowledge Graph Agent mark

#### Scenario: Tab icon
- **WHEN** any page of the platform is open in a browser
- **THEN** the tab icon is the SKAI Knowledge Graph Agent mark

### Requirement: Readable in light and dark themes
The SKAI Knowledge Graph Agent logo and the SKAI footer SHALL stay legible in both the light and the dark colour scheme.

#### Scenario: Dark scheme
- **WHEN** the browser uses a dark colour scheme
- **THEN** the "SKAI" wordmark in the header uses a lighter blue-to-cyan gradient, and "Knowledge Graph Agent" uses the light muted text colour
- **AND** the SKAI logo in the footer sits on a light background so its grey and navy lettering remain visible
