class ImportCancelled(Exception):
    pass


def check_cancel(cancel):
    if cancel and cancel():
        raise ImportCancelled('Importación cancelada; fuentes intactas')
