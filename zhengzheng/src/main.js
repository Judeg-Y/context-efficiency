'use strict';

// 入口：抖音小游戏从 game.js 进这里。

const { createGame } = require('./game');

const game = createGame();
game.start();

module.exports = game;
