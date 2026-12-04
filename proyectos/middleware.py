from django.utils.cache import add_never_cache_headers


def sin_cache(get_response):
    """Ninguna página del sistema se guarda en cachés intermedias.

    Todo lo que entrega Django es privado (según la sesión o el código del
    cliente). Cloudflare guarda por extensión archivos como .pdf aunque la
    respuesta dependa de la sesión, y se los entregaría a cualquiera.
    Los archivos estáticos los sirve Nginx y no pasan por aquí.
    """

    def middleware(request):
        response = get_response(request)
        if "Cache-Control" not in response:
            # max-age=0, no-cache, no-store, must-revalidate, private
            add_never_cache_headers(response)
        return response

    return middleware
