# SUHAASA V15 — Frontend Approval Candidate

This version is intended for business-owner design approval before backend work begins.

## Final polish pass
- Removed placeholder `href="#"` footer links.
- Added usable footer help interactions for Contact, Shipping, Returns and FAQs.
- Added newsletter/story navigation in the footer.
- Added keyboard focus states for links, buttons, inputs and selects.
- Added Escape/backdrop closing for the cart drawer and footer information modal.
- Added dialog semantics and accessible labels to key overlays and quantity controls.
- Made product Quick View accessible on touch/mobile layouts.
- Added reduced-motion support for users who prefer less animation.
- Kept the textile/craft Our Story direction.

## Content intentionally left for the approved brand data
The business email, phone number, social handles, final shipping policy, return policy and FAQ answers are not invented. The UI is ready for those real details once supplied by the business.

## Validation note
A production build was successfully executed with `VITE_API_BASE_URL=https://api.example.invalid/api`, an HTTPS placeholder URL used only to exercise build-time configuration validation. The build confirms that the frontend bundle compiles; it does not verify connectivity to the production API.

The full browser regression suite was not rerun after this approval candidate was updated. Accessibility testing with assistive technology and manual responsive checks across mobile, tablet and desktop viewports remain outstanding. This document does not claim production readiness.
