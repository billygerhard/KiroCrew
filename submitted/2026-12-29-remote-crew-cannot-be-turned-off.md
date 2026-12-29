---
title: Remote Crew can't be turned off in Settings, and the Local switcher stays with no crews
labels: bug
issue: https://github.com/kirodotdev/KiroCrew/issues/62433
---

## What

Someone who turned Remote Crew on, or never used it, has no way in the dashboard to turn
it off and get the **Local** crew switcher out of the top bar. On a phone the switcher
takes a large part of the header.

Two causes, both read in the code on upstream `main` at 81459af7aa:

1. **Settings → Remote Crew can only turn the feature on.** In
   `website/src/pages/settings/RemoteCrewPanel.tsx`, the only write is
   `api.patchConfig('instances.enabled', true)`. The Disable button exists only in the
   old `InstancesPanel` component, which the settings page no longer renders.
   `docs/remote-crew.md` says the page "has the same toggle" as
   `kirocrew config set instances.enabled`, so the docs and the page disagree.
2. **Turning it off from the command line may not remove the switcher.**
   `TeamCrewsSwitcher` in `website/src/components/TeamCrewsGroup.tsx` computes
   `showGroup = !(hidden || (crews.length === 0 && !accountLabel && !failed && !offDomain))`.
   When the gateway names a signed-in Kiro account, an empty list still shows the group,
   and `InstanceTabBar` keeps the bar up for that group even while `instances.enabled`
   is `false`. No setting hides it. The only way out is to sign out of the Kiro account.

## Steps

1. Sign in with a Kiro account that has no Shared Crews. Add no SSH or SSM crews.
2. Open Settings → Remote Crew with the feature on. There is no control to turn it off.
3. Run `kirocrew config set instances.enabled false` and reload the dashboard.

## Expected

- Settings → Remote Crew has a control to turn the feature off.
- With Remote Crew off and no crew to open, the top bar shows no crew switcher, whether or
  not a Kiro account is signed in.

## Actual

- The page offers only the enable action, and only once the feature is already off.
- By the code above, the **Local** button and its menu arrow stay, with an empty group.

The missing control and the button were seen on a phone. Step 3's result comes from reading
the code and was not checked on a live page.

## Suggested fix

- Add the turn-off control to `RemoteCrewPanel`.
- While the instances list answers `instances_disabled`, show the group only when there is
  at least one crew to open.
- `TeamCrewsGroup.test.tsx` pins the empty group showing when an account is named, and
  `docs/remote-crew.md` describes it. Both would need the "Remote Crew is off" case added.

## Related

- #38801 made the relay list appear with no settings.
- #46391 proposed hiding an offline Remote Crews row on one device.
