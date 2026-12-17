FROM nginx:1.27-alpine
RUN apk add --no-cache python3
COPY canon-maps.conf /etc/nginx/conf.d/00-canon-maps.conf
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY refresh_jobs.py /usr/local/bin/refresh_jobs.py
COPY api_server.py /usr/local/bin/api_server.py
COPY accounts.py /usr/local/bin/accounts.py
COPY employers.py /usr/local/bin/employers.py
COPY seo_pages.py /usr/local/bin/seo_pages.py
COPY cities.py /usr/local/bin/cities.py
COPY docker-entrypoint.sh /docker-entrypoint-yuphired.sh
COPY public /usr/share/nginx/html
RUN chmod +x /usr/local/bin/refresh_jobs.py /usr/local/bin/api_server.py /usr/local/bin/accounts.py /usr/local/bin/employers.py /usr/local/bin/seo_pages.py /usr/local/bin/cities.py /docker-entrypoint-yuphired.sh \
    && python3 -m py_compile /usr/local/bin/refresh_jobs.py /usr/local/bin/api_server.py /usr/local/bin/accounts.py /usr/local/bin/employers.py /usr/local/bin/seo_pages.py /usr/local/bin/cities.py \
    && nginx -t
EXPOSE 8080
ENTRYPOINT ["/docker-entrypoint-yuphired.sh"]
