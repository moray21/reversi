# Python用パッケージ

## ビルド

```console
$ uv run maturin build
```

## uv環境の更新

```console
$ uv sync --reinstall-package reversi-core
```


## 使用方法

```python
from reversi_core import GameState, RandomAi, NegamaxAi

game = GameState(8)

# 合法手の確認
legal_points = game.get_legal_points()
print(legal_points)

# 手番の確認 (1が黒、-1が白)
print(game.get_turn())

# 石を置く
game.put_disc(3, 2)

# 終了判定 (Trueが終了)
print(game.is_game_over())

# ランダムAI
random_ai = RandomAi(0)
random_ai.select_hand(game)

# NegamaxAI
negamax_ai = NegamaxAi(3)
negamax_ai.select_hand(game)
```
