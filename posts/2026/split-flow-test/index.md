---
title: "Test: full flow with posts and tooling on separate branches"
id: split-flow-test
date: "2026-12-29T14:00:00-08:00"
draft: false
origin: community
description: "A test post that checks the whole publishing flow after the tooling moved to its own branch."
authors:
  - marta-lis
categories:
  - Open Source
tags:
  - GitHub
  - example
images:
  - cover.png
---

This post (updated on 29 December) checks the whole flow after the split: posts live on `main`, and the build and publishing tooling lives on the `tools` branch.

## What should happen

1. The check and the preview fetch the tooling from the `tools` branch.
2. After the merge, the publisher creates the author Marta Lis and this post as a draft.

## Update

This section was added in an edit to an existing post. After the merge it should replace the post body in WordPress.

## Late change from git

This paragraph was added in git after marketing edited the post. It must not reach WordPress.
