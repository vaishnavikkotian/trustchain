// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

/// Write-once registry of product-unit hashes. There is no update or delete function.
contract ProductRegistry {
    struct Record {
        string productUid;
        bytes32 dataHash;
        string manufacturerRef;
        uint256 timestamp;
        uint256 blockNumber;
    }

    address public immutable owner;
    mapping(string => Record) public records; // key: unit serial number

    event Registered(string serialNo, string productUid, bytes32 dataHash, string manufacturerRef);

    constructor() {
        owner = msg.sender;
    }

    function register(string calldata serialNo, string calldata productUid, bytes32 dataHash, string calldata manufacturerRef) external {
        require(msg.sender == owner, "not authorised");
        require(records[serialNo].timestamp == 0, "serial already registered");
        records[serialNo] = Record(productUid, dataHash, manufacturerRef, block.timestamp, block.number);
        emit Registered(serialNo, productUid, dataHash, manufacturerRef);
    }
}
