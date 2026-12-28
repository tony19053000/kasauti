"""A PDF becomes pictures of its pages. After that, every page is an ordinary image for Kasauti.

app.py adds POST /api/pdf to the web app. worker.py draws the pages in a process of its own, with limits for time and memory.
The engine (kasauti/, bundle/) knows nothing about PDFs. Libraries and licences: THIRD_PARTY.md.
"""
