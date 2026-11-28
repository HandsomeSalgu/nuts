// Copyright 2026 Jonathan Darko Adoo
// SPDX-License-Identifier: BSD-3-Clause
// A201 changes: tests for the A201 calibration file.

#include <gtest/gtest.h>

#include <cmath>
#include <cstdlib>
#include <fstream>
#include <map>
#include <string>

#include "so101_hardware/calibration.hpp"

using so101_hardware::JointMapping;
using so101_hardware::MotorCalibration;

namespace
{
std::string data_file(const std::string & name)
{
  const char * dir = std::getenv("TEST_DATA_DIR");
  return std::string(dir ? dir : ".") + "/" + name;
}

std::string write_temp(const std::string & content)
{
  const std::string path = testing::TempDir() + "so101_calibration_test.json";
  std::ofstream(path) << content;
  return path;
}

constexpr double kRadPerTick = 2.0 * M_PI / 4095.0;
}  // namespace

// The follower calibration this arm was set up with in LeRobot (my_follower).
TEST(Calibration, LoadsLeRobotFile)
{
  const auto cal = so101_hardware::load_lerobot_calibration(
    data_file("example_follower_calibration.json"));
  ASSERT_EQ(cal.size(), 6u);
  EXPECT_EQ(cal.at("shoulder_pan").id, 1);
  EXPECT_EQ(cal.at("shoulder_lift").homing_offset, -1767);
  EXPECT_EQ(cal.at("gripper").id, 6);
  EXPECT_EQ(cal.at("gripper").range_min, 1480);
  EXPECT_EQ(cal.at("gripper").range_max, 3164);
}

TEST(Calibration, RejectsBadFiles)
{
  EXPECT_THROW(so101_hardware::load_lerobot_calibration("/nonexistent.json"),
    std::runtime_error);
  EXPECT_THROW(so101_hardware::load_lerobot_calibration(write_temp("{}")), std::runtime_error);
  EXPECT_THROW(
    so101_hardware::load_lerobot_calibration(
      write_temp(R"({"a": {"id": 1, "drive_mode": 0, "homing_offset": 0}})")),
    std::runtime_error);
  EXPECT_THROW(
    so101_hardware::load_lerobot_calibration(
      write_temp(
        R"({"a": {"id": 1, "drive_mode": 0, "homing_offset": 0, "range_min": 900,
        "range_max": 800}})")),
    std::runtime_error);
}

TEST(JointMapping, CenteredMatchesLeRobotDegrees)
{
  // shoulder_pan of my_follower: range [751, 3385], mid 2068.
  MotorCalibration c{1, 0, 1355, 751, 3385};
  const auto m = JointMapping::centered(c);
  EXPECT_NEAR(m.ticks_to_position(2068), 0.0, 1e-12);
  // LeRobot: degrees = (ticks - mid) * 360 / 4095
  const double degrees = (3000 - 2068) * 360.0 / 4095.0;
  EXPECT_NEAR(m.ticks_to_position(3000), degrees * M_PI / 180.0, 1e-12);
  EXPECT_EQ(m.position_to_ticks(0.0), 2068);
  EXPECT_EQ(m.position_to_ticks(m.ticks_to_position(1234)), 1234);
  EXPECT_NEAR(m.ticks_to_velocity(100), 100 * kRadPerTick, 1e-12);
}

TEST(JointMapping, CenteredClampsToCalibratedRange)
{
  MotorCalibration c{1, 0, 0, 751, 3385};
  const auto m = JointMapping::centered(c);
  EXPECT_EQ(m.position_to_ticks(10.0), 3385);
  EXPECT_EQ(m.position_to_ticks(-10.0), 751);
}

TEST(JointMapping, CenteredDriveModeReverses)
{
  MotorCalibration c{1, 1, 0, 1000, 3000};
  const auto m = JointMapping::centered(c);
  EXPECT_NEAR(m.ticks_to_position(2100), -100 * kRadPerTick, 1e-12);
  EXPECT_EQ(m.position_to_ticks(-100 * kRadPerTick), 2100);
}

TEST(JointMapping, LinearGripperSpansJointLimits)
{
  // gripper of my_follower: range [1480, 3164]; closed at range_min (LeRobot 0 %).
  MotorCalibration c{6, 0, -1079, 1480, 3164};
  const auto m = JointMapping::linear(c, -0.174533, 1.74533);
  EXPECT_NEAR(m.ticks_to_position(1480), -0.174533, 1e-9);
  EXPECT_NEAR(m.ticks_to_position(3164), 1.74533, 1e-9);
  EXPECT_EQ(m.position_to_ticks(-0.174533), 1480);
  EXPECT_EQ(m.position_to_ticks(1.74533), 3164);
  EXPECT_EQ(m.position_to_ticks(5.0), 3164);
  // SRDF `open` (1.5) and `closed` (-0.17) land inside the range.
  EXPECT_GT(m.position_to_ticks(1.5), 2900);
  EXPECT_LT(m.position_to_ticks(-0.17), 1490);
}

TEST(JointMapping, LinearDriveModeReverses)
{
  MotorCalibration c{6, 1, 0, 1000, 3000};
  const auto m = JointMapping::linear(c, 0.0, 2.0);
  EXPECT_NEAR(m.ticks_to_position(3000), 0.0, 1e-12);
  EXPECT_NEAR(m.ticks_to_position(1000), 2.0, 1e-12);
  EXPECT_EQ(m.position_to_ticks(0.5), 2500);
}

// A201: robot/config/arm_calibration.yaml and its formula
// rad = sign * wrap(raw - raw_zero) * 2*pi / 4096.
namespace
{
constexpr double kA201RadPerTick = 2.0 * M_PI / 4096.0;

std::string a201_file()
{
  const char * path = std::getenv("A201_CALIBRATION");
  return path ? path : "arm_calibration.yaml";
}
}  // namespace

TEST(A201Calibration, LoadsArmCalibration)
{
  const auto cal = so101_hardware::load_a201_calibration(a201_file());
  ASSERT_EQ(cal.size(), 5u);
  const auto & pan = cal.at("shoulder_pan");
  EXPECT_EQ(pan.id, 1);
  EXPECT_EQ(pan.raw_zero, 2026);
  EXPECT_EQ(pan.range_min, 663);
  EXPECT_EQ(pan.range_max, 3388);
  EXPECT_EQ(pan.drive_mode, 0);
  EXPECT_TRUE(pan.has_homing_offset);
  EXPECT_EQ(pan.homing_offset, 85);
  EXPECT_FALSE(pan.continuous);
  const auto & roll = cal.at("wrist_roll");
  EXPECT_EQ(roll.id, 5);
  EXPECT_EQ(roll.raw_zero, 4004);
  EXPECT_TRUE(roll.continuous);
}

TEST(A201Calibration, RejectsBadFiles)
{
  const auto load = [](const std::string & text) {
      return so101_hardware::load_a201_calibration(write_temp(text));
    };
  EXPECT_THROW(so101_hardware::load_a201_calibration("/nonexistent.yaml"), std::runtime_error);
  EXPECT_THROW(load("joints: {}"), std::runtime_error);
  EXPECT_THROW(load("joints: {a: {id: 1, sign: 1}}"), std::runtime_error);  // no raw_zero
  EXPECT_THROW(load("joints: {a: {id: 1, raw_zero: 2000, sign: 2}}"), std::runtime_error);
  // only one of raw_min / raw_max
  EXPECT_THROW(load("joints: {a: {id: 1, raw_zero: 2000, sign: 1, raw_min: 100}}"),
    std::runtime_error);
  // raw_zero outside the range
  EXPECT_THROW(
    load("joints: {a: {id: 1, raw_zero: 50, sign: 1, raw_min: 100, raw_max: 3000}}"),
    std::runtime_error);
}

TEST(A201Mapping, WrapTicks)
{
  EXPECT_EQ(so101_hardware::wrap_ticks(0), 0);
  EXPECT_EQ(so101_hardware::wrap_ticks(2047), 2047);
  EXPECT_EQ(so101_hardware::wrap_ticks(2048), -2048);
  EXPECT_EQ(so101_hardware::wrap_ticks(-2049), 2047);
  EXPECT_EQ(so101_hardware::wrap_ticks(4095), -1);
  EXPECT_EQ(so101_hardware::wrap_ticks(-4095), 1);
}

TEST(A201Mapping, ZeroedMatchesCalibrationFormula)
{
  const auto cal = so101_hardware::load_a201_calibration(a201_file());
  const auto m = JointMapping::zeroed(cal.at("shoulder_pan"));  // raw_zero 2026
  EXPECT_NEAR(m.ticks_to_position(2026), 0.0, 1e-12);
  EXPECT_NEAR(m.ticks_to_position(2063), 37 * kA201RadPerTick, 1e-12);  // raw_pose
  EXPECT_NEAR(m.ticks_to_position(663), (663 - 2026) * kA201RadPerTick, 1e-12);
  EXPECT_EQ(m.position_to_ticks(0.0), 2026);
  EXPECT_EQ(m.position_to_ticks(m.ticks_to_position(3000)), 3000);
  EXPECT_EQ(m.position_to_ticks(10.0), 3388);  // clamped to raw_max
  EXPECT_NEAR(m.ticks_to_velocity(100), 100 * kA201RadPerTick, 1e-12);
  EXPECT_NEAR(m.velocity_to_ticks(100 * kA201RadPerTick), 100, 1e-9);
}

TEST(A201Mapping, ZeroedWrapsAndReverses)
{
  MotorCalibration c;
  c.raw_zero = 100;
  c.drive_mode = 1;  // sign -1
  c.range_min = 0;
  c.range_max = 4095;
  const auto m = JointMapping::zeroed(c);
  EXPECT_NEAR(m.ticks_to_position(110), -10 * kA201RadPerTick, 1e-12);
  // 4000 is 196 ticks below raw_zero across the 0/4095 seam
  EXPECT_NEAR(m.ticks_to_position(4000), 196 * kA201RadPerTick, 1e-12);
}

TEST(A201Mapping, ContinuousIsNotWrapped)
{
  const auto cal = so101_hardware::load_a201_calibration(a201_file());
  const auto m = JointMapping::zeroed(cal.at("wrist_roll"));  // raw_zero 4004
  // multi-turn ticks: two and a half turns forward
  EXPECT_NEAR(m.ticks_to_position(4004 + 2.5 * 4096), 5.0 * M_PI, 1e-9);
  EXPECT_NEAR(m.ticks_to_position(4004 - 4096), -2.0 * M_PI, 1e-9);
}
