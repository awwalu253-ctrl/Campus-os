
from flask import Blueprint, Response

bp = Blueprint("seo", __name__)


@bp.get("/robots.txt")
def robots():
    content = """User-agent: *
Allow: /

Disallow: /home
Disallow: /admin/
Disallow: /profile
Disallow: /tasks/
Disallow: /study/
Disallow: /marketplace/mine
Disallow: /marketplace/saved
Disallow: /marketplace/cart
Disallow: /notifications/
Disallow: /onboarding

Sitemap: https://getcampusos.com.ng/sitemap.xml
"""
    return Response(content, mimetype="text/plain")


@bp.get("/sitemap.xml")
def sitemap():
    content = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url>
    <loc>https://getcampusos.com.ng/</loc>
    <changefreq>weekly</changefreq>
    <priority>1.0</priority>
  </url>
</urlset>
"""
    return Response(content, mimetype="application/xml")
