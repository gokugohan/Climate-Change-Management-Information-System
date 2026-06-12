path = '/app/static/vendor/bootstrap-icons/bootstrap-icons.min.css'
with open(path, 'r') as f:
    content = f.read()

# The CSS references fonts/ relative to itself. Since this file will be served
# at /static/vendor/bootstrap-icons/bootstrap-icons.min.css, the font URLs
# fonts/bootstrap-icons.woff2 will resolve to /static/vendor/bootstrap-icons/fonts/...
# which is exactly where we put them. No patching needed!
# Just verify the font files exist:
import os
fonts_dir = '/app/static/vendor/bootstrap-icons/fonts'
print("Font files:", os.listdir(fonts_dir))
