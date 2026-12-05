const { expect } = require("chai");
const { ethers, network } = require("hardhat");

describe("Existing staking mint authority", function () {
  it("cannot be seized by another account or permanently set to zero", async function () {
    const [owner, stranger] = await ethers.getSigners();
    const token = await (await ethers.getContractFactory("MWANJESAToken")).deploy();
    const staking = await (await ethers.getContractFactory("TessStaking")).deploy(await token.getAddress());
    await expect(token.connect(stranger).setStakingContract(await staking.getAddress())).to.be.reverted;
    await expect(token.setStakingContract(ethers.ZeroAddress)).to.be.reverted;
    await (await token.setStakingContract(await staking.getAddress())).wait();
    await expect(token.setStakingContract(owner.address)).to.be.revertedWith("Already set");
    await expect(token.connect(stranger).mintReward(stranger.address, 1)).to.be.revertedWith("Not staking contract");
  });

  it("the real local deployment links staking before reporting success, and a reward can be claimed", async function () {
    const { main } = require("../scripts/deploy");
    const addresses = await main({ writeManifest: false });
    const [owner] = await ethers.getSigners();
    const token = await ethers.getContractAt("MWANJESAToken", addresses.MWANJESAToken);
    const staking = await ethers.getContractAt("TessStaking", addresses.TessStaking);
    expect(await token.stakingContract()).to.equal(addresses.TessStaking);
    const amount = ethers.parseEther("100");
    await (await token.approve(addresses.TessStaking, amount)).wait();
    await (await staking.stake(amount, 0)).wait();
    const before = await token.balanceOf(owner.address);
    await network.provider.send("evm_increaseTime", [86400]);
    await network.provider.send("evm_mine");
    await expect(staking.claimRewards()).to.emit(staking, "RewardsClaimed");
    expect(await token.balanceOf(owner.address)).to.be.greaterThan(before);
    expect(await staking.totalStaked()).to.equal(amount);
    await (await staking.unstake(amount)).wait();
    expect(await staking.totalStaked()).to.equal(0);
  });
});
