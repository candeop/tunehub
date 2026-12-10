import os
import shutil

import click

from app.storage import uploads_root
from rosemary.app_context import rosemary_app_context


@click.command(
    "clear:uploads",
    help="Clears the contents of the configured upload directory.",
)
def clear_uploads():
    with rosemary_app_context():
        uploads_dir = uploads_root()

        if not os.path.isdir(uploads_dir):
            click.echo(
                click.style(
                    "The upload directory does not exist.",
                    fg="yellow",
                )
            )
            return

        try:
            for filename in os.listdir(uploads_dir):
                file_path = os.path.join(uploads_dir, filename)

                if os.path.isfile(file_path) or os.path.islink(file_path):
                    os.remove(file_path)
                elif os.path.isdir(file_path):
                    shutil.rmtree(file_path)

            click.echo(
                click.style(
                    "The contents of the upload directory have been successfully cleared.",
                    fg="green",
                )
            )
        except OSError as exc:
            raise click.ClickException(f"Error clearing the upload directory: {exc}") from exc
