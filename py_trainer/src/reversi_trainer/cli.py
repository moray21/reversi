"""学習のエントリーポイント"""

import click

from .pvnet import cli as pvnet_cli


@click.group()
def cli() -> None:
    """学習コマンド"""
    pass


cli.add_command(pvnet_cli.main, "pvnet")
