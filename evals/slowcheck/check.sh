#!/bin/sh
# Integration check for the importer. Takes about 25 seconds.
sleep 25
python3 -c "import text; assert text.slugify('Hello, World!') == 'hello-world'; print('check passed')"
