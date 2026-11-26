ARG ERPNEXT_IMAGE=frappe/erpnext:v16.61.0
FROM ${ERPNEXT_IMAGE}

# The larkspur app has no third-party Python dependencies, so a .pth entry
# replaces `pip install -e`: the build needs no package index.
COPY --chown=frappe:frappe . /home/frappe/frappe-bench/apps/larkspur
RUN cd /home/frappe/frappe-bench \
 && PURELIB="$(env/bin/python -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')" \
 && echo "/home/frappe/frappe-bench/apps/larkspur" > "${PURELIB}/larkspur.pth" \
 && env/bin/python -c "import larkspur, larkspur.hooks as h; print(h.app_name, larkspur.__version__)"

ARG LARKSPUR_REVISION=dev
LABEL org.opencontainers.image.revision="${LARKSPUR_REVISION}" \
      org.opencontainers.image.title="larkspur-erpnext" \
      org.opencontainers.image.description="ERPNext v16 plus the larkspur app (fictitious Larkspur Field Supply Co. sandbox)"
