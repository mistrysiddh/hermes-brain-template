# Things3 scripts: notice

The three `.applescript` files here are copied unchanged from
https://github.com/pholbo/getting-things-adhdone (`skills/things3-export/`),
which is MIT licensed.

MIT License. Copyright (c) the getting-things-adhdone authors. Permission is
granted, free of charge, to use, copy, modify and distribute this software,
provided this notice is kept. The software is provided "as is", without warranty
of any kind.

They are read-only: they ask Things3 for to-dos and print them, and change
nothing in Things3.

**Not run by the maintainer of this template.** They need macOS and the Things3
app, and the template is developed on Linux and Windows. They have not been
executed here. The Python side that reads their output (`adhd_things.py`) is
tested on sample text only. Try them on a copy of your data first.

Their dates come out in your Mac's own date format, so the Python side only
turns a date into an ISO date when it recognises the format.
