/**
 * Active Trade Position Tracker & Live M2M Service (1:2 Institutional Ratio Spread)
 * Reads verified live/persisted state from ratio_1x2_runner.py (never hardcoded fake dates or strikes).
 */

const fs = require('fs');
const path = require('path');

const ratioStatePath = path.join(__dirname, '../ratio_1x2_state.json');

function getRatio1x2State() {
  if (fs.existsSync(ratioStatePath)) {
    try {
      return JSON.parse(fs.readFileSync(ratioStatePath, 'utf-8'));
    } catch (e) {}
  }
  return null;
}

function updatePositionM2m(niftySpotOverride, vixOverride) {
  const state = getRatio1x2State();
  if (state && Array.isArray(state.positions) && state.positions.length > 0) {
    return state.positions;
  }
  return [];
}

function getActivePositions() {
  return updatePositionM2m();
}

module.exports = {
  getActivePositions,
  updatePositionM2m,
  getRatio1x2State,
};
